"""
AI Object and Person Recognition System

This is a beginner-friendly Python application that performs:
1. Real-time object detection using YOLOv8 on a laptop webcam.
2. Face recognition (using the face_recognition library) when a "person" is detected.
3. Displays names, confidence levels, and database details (Name, Age, Role) on the video feed.
4. Announces detected objects and recognized names using non-blocking, throttled Text-to-Speech (TTS).

Created in Python 3.10.
"""

import os
import cv2
import json
import time
import queue
import threading
import numpy as np

# Import machine learning and computer vision libraries
from ultralytics import YOLO
import face_recognition

# Import pythoncom for Windows background thread COM initialization (required for pyttsx3)
import pythoncom
import pyttsx3

# ==========================================
# 1. TEXT-TO-SPEECH (TTS) BACKGROUND ENGINE
# ==========================================
class ThreadedTTS:
    """
    Manages voice synthesis in a background thread to prevent the webcam stream 
    from freezing while the computer is speaking.
    """
    def __init__(self):
        self.speech_queue = queue.Queue()
        self.running = True
        self.thread = threading.Thread(target=self._tts_worker, daemon=True)
        self.thread.start()

    def _tts_worker(self):
        """
        Background worker thread that runs the TTS engine.
        """
        # On Windows, COM must be initialized for SAPI5 to run in a background thread.
        pythoncom.CoInitialize()
        
        # Initialize the TTS engine
        engine = pyttsx3.init()
        engine.setProperty('rate', 150)  # Moderate speech speed
        
        while self.running:
            try:
                # Check for speech requests in the queue (non-blocking lookup with timeout)
                text = self.speech_queue.get(timeout=1.0)
                if text is None:
                    break
                
                # Speak the text
                engine.say(text)
                engine.runAndWait()
                self.speech_queue.task_done()
            except queue.Empty:
                continue
            except Exception as e:
                print(f"[TTS Thread Error] {e}")
                
        # Uninitialize COM when the thread terminates
        pythoncom.CoUninitialize()

    def speak(self, text):
        """Adds a line of text to the speech queue."""
        if self.running:
            self.speech_queue.put(text)

    def stop(self):
        """Stops the TTS thread."""
        self.running = False
        self.speech_queue.put(None)
        self.thread.join()

# Initialize the global TTS engine
tts_engine = ThreadedTTS()

# Throttling configuration for voice output (cooldown in seconds)
SPEECH_COOLDOWN = 10.0
last_spoken = {}

def announce(label):
    """
    Announces the label via TTS, applying a cooldown to prevent constant repetition.
    """
    current_time = time.time()
    if label not in last_spoken or (current_time - last_spoken[label]) > SPEECH_COOLDOWN:
        last_spoken[label] = current_time
        
        # Formulate a natural announcement
        if label.startswith("person:"):
            name = label.split(":", 1)[1]
            if name == "Unknown":
                text = "Unknown person detected"
            else:
                text = f"{name} detected"
        else:
            text = f"{label} detected"
            
        print(f"[Speech] Speaking: {text}")
        tts_engine.speak(text)

# ==========================================
# 2. FACE DATABASE LOADING
# ==========================================
known_face_encodings = []
known_face_metadata = []

def load_face_database():
    """
    Loads known face images and metadata from person_data.json and the known_faces folder.
    """
    database_file = "person_data.json"
    faces_folder = "known_faces"

    print("\n--- Loading Face Database ---")
    if not os.path.exists(database_file):
        print(f"[Error] Database file '{database_file}' not found.")
        return

    try:
        with open(database_file, "r") as f:
            database = json.load(f)
    except Exception as e:
        print(f"[Error] Failed to read '{database_file}': {e}")
        return

    for filename, details in database.items():
        image_path = os.path.join(faces_folder, filename)
        if not os.path.exists(image_path):
            print(f"[Warning] Image file '{image_path}' not found. Skipping {details.get('name')}.")
            continue

        try:
            # Load image using face_recognition
            image = face_recognition.load_image_file(image_path)
            # Find face encodings (takes the first face found in the image)
            encodings = face_recognition.face_encodings(image)
            
            if len(encodings) > 0:
                known_face_encodings.append(encodings[0])
                known_face_metadata.append(details)
                print(f"[Success] Loaded face for {details['name']} ({details['role']})")
            else:
                print(f"[Warning] No face found in image '{image_path}'. Skipping.")
        except Exception as e:
            print(f"[Error] Failed to process image '{image_path}': {e}")
            
    print(f"Loaded {len(known_face_encodings)} known face(s) successfully:")
    for i, meta in enumerate(known_face_metadata, 1):
        print(f"  {i}. Name: {meta['name']} | Age: {meta['age']} | Role: {meta['role']}")
    print()

# ==========================================
# 3. MAIN CAMERA & RECOGNITION LOOP
# ==========================================
def main():
    # Load the face database
    load_face_database()

    # Initialize the YOLOv8 Object Detection Model (uses small Nano model 'yolov8n.pt')
    print("Loading YOLOv8 model (downloads 'yolov8n.pt' if not present)...")
    try:
        yolo_model = YOLO("yolov8n.pt")
        print("YOLOv8 loaded successfully.")
    except Exception as e:
        print(f"[Error] Failed to load YOLOv8 model: {e}")
        return

    # Start webcam capture (0 is usually the default laptop webcam)
    print("Opening webcam...")
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("[Error] Could not open webcam. Make sure it is connected and not in use by another app.")
        return

    print("\n==============================================")
    print("AI Object and Person Recognition System Active!")
    print("Press 'q' in the camera window to exit.")
    print("==============================================\n")

    # Allowed classes to detect (Ignore all other classes)
    ALLOWED_CLASSES = {"person", "cell phone", "laptop", "bottle", "chair", "book", "keyboard", "mouse"}

    # Performance tuning: run face recognition every N frames instead of every frame
    face_check_interval = 3
    frame_count = 0
    
    # Face tracking and stability variables
    tracks = []
    next_track_id = 0
    dist_threshold = 80  # Max distance in pixels to associate a face box center across frames

    while True:
        ret, frame = cap.read()
        if not ret:
            print("[Error] Failed to read frame from webcam.")
            break

        frame_count += 1
        current_time = time.time()

        # -----------------------------
        # A. YOLOv8 Object Detection
        # -----------------------------
        # Run YOLOv8 on the BGR frame
        yolo_results = yolo_model(frame, verbose=False)
        
        person_detected = False

        # Parse the object detections
        for result in yolo_results:
            boxes = result.boxes
            for box in boxes:
                # Bounding box coordinates
                x1, y1, x2, y2 = map(int, box.xyxy[0])
                confidence = float(box.conf[0])
                class_id = int(box.cls[0])
                class_name = yolo_model.names[class_id]

                # Filter detections to allowed classes only
                if class_name not in ALLOWED_CLASSES:
                    continue

                # Set flag if a person is in the frame
                if class_name == "person":
                    person_detected = True

                # Draw YOLO bounding box (Blue for general objects)
                cv2.rectangle(frame, (x1, y1), (x2, y2), (255, 128, 0), 2)
                
                # Show label & confidence
                label_text = f"{class_name.upper()} {confidence*100:.0f}%"
                cv2.putText(frame, label_text, (x1, y1 - 10), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 128, 0), 2)
                
                # Queue speech for non-person objects
                if class_name != "person":
                    announce(class_name)

        # -----------------------------
        # B. Face Recognition (when "person" is detected)
        # -----------------------------
        if person_detected:
            # Optimize: Run face recognition only once every few frames to maintain FPS
            if frame_count % face_check_interval == 0 or len(tracks) == 0:
                # Convert the frame to RGB (face_recognition requires RGB)
                rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                
                # Find all face locations and encodings in the entire frame
                face_locations = face_recognition.face_locations(rgb_frame)
                face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)
                
                updated_tracks = []
                
                for face_box, face_encoding in zip(face_locations, face_encodings):
                    top, right, bottom, left = face_box
                    face_center = ((left + right) // 2, (top + bottom) // 2)
                    
                    # Find the best matching track from the previous frame
                    best_track = None
                    best_dist = float('inf')
                    
                    for track in tracks:
                        t_top, t_right, t_bottom, t_left = track["box"]
                        track_center = ((t_left + t_right) // 2, (t_top + t_bottom) // 2)
                        
                        dist = np.sqrt((face_center[0] - track_center[0])**2 + (face_center[1] - track_center[1])**2)
                        if dist < dist_threshold:
                            if dist < best_dist:
                                best_dist = dist
                                best_track = track
                                
                    name = "Unknown"
                    age = None
                    role = None
                    confidence = 0.0
                    is_known = False
                    
                    # Compare with known face encodings
                    if len(known_face_encodings) > 0:
                        # Set tolerance to 0.6 for recognition threshold
                        matches = face_recognition.compare_faces(known_face_encodings, face_encoding, tolerance=0.6)
                        face_distances = face_recognition.face_distance(known_face_encodings, face_encoding)
                        
                        if len(face_distances) > 0:
                            best_match_idx = np.argmin(face_distances)
                            best_dist_val = face_distances[best_match_idx]
                            
                            if matches[best_match_idx]:
                                metadata = known_face_metadata[best_match_idx]
                                name = metadata["name"]
                                age = metadata["age"]
                                role = metadata["role"]
                                # Convert face distance to confidence percentage:
                                # 0.0 distance -> 100%, 0.6 distance -> 50%
                                confidence = (1.0 - (best_dist_val / 1.2)) * 100
                                is_known = True

                    if best_track is not None:
                        # Match found! Update the existing track
                        if is_known:
                            best_track["identity"] = name
                            best_track["age"] = age
                            best_track["role"] = role
                            best_track["confidence"] = confidence
                            best_track["last_known_match_time"] = current_time
                        else:
                            # Keep last recognized known identity for up to 3.0 seconds
                            time_since_last_match = current_time - best_track.get("last_known_match_time", 0.0)
                            if time_since_last_match <= 3.0:
                                # Retain prior identity
                                pass
                            else:
                                # Over 3 seconds, downgrade to Unknown
                                best_track["identity"] = "Unknown"
                                best_track["age"] = None
                                best_track["role"] = None
                                best_track["confidence"] = 0.0
                                
                        best_track["box"] = face_box
                        best_track["last_seen"] = current_time
                        updated_tracks.append(best_track)
                        tracks.remove(best_track)
                    else:
                        # No matching track found! Create a new track
                        new_track = {
                            "id": next_track_id,
                            "box": face_box,
                            "identity": name,
                            "age": age,
                            "role": role,
                            "confidence": confidence,
                            "last_seen": current_time,
                            "last_known_match_time": current_time if is_known else 0.0
                        }
                        next_track_id += 1
                        updated_tracks.append(new_track)
                
                # Keep active tracks that weren't matched in this frame but were seen in the last 1.0 second
                for track in tracks:
                    if current_time - track["last_seen"] <= 1.0:
                        updated_tracks.append(track)
                        
                tracks = updated_tracks

        # -----------------------------
        # C. Draw & Announce Tracked Faces
        # -----------------------------
        for track in list(tracks):
            # Expire tracks that haven't been updated in the last 1.0 second
            if current_time - track["last_seen"] > 1.0:
                tracks.remove(track)
                continue

            top, right, bottom, left = track["box"]
            identity = track["identity"]
            is_known = (identity != "Unknown")

            # Draw green box for known individuals, red for unknown
            color = (0, 255, 0) if is_known else (0, 0, 255)
            cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
            
            # Draw metadata info panel
            overlay_x = left
            overlay_y = bottom + 20
            
            if is_known:
                cv2.putText(frame, f"Name: {identity}", (overlay_x, overlay_y), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
                cv2.putText(frame, f"Confidence: {track['confidence']:.0f}%", (overlay_x, overlay_y + 20), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
                cv2.putText(frame, f"Age: {track['age']}", (overlay_x, overlay_y + 40), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
                cv2.putText(frame, f"Role: {track['role']}", (overlay_x, overlay_y + 60), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
            else:
                cv2.putText(frame, "Unknown Person", (overlay_x, overlay_y), 
                            cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)

            # Speak name or Unknown (throttled by 10s cooldown globally)
            announce(f"person:{identity}")

        # Display the live video feed
        cv2.imshow("AI Object & Person Recognition System", frame)

        # Break loop when 'q' is pressed
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    # Clean up and exit
    print("\nShutting down system...")
    cap.release()
    cv2.destroyAllWindows()
    tts_engine.stop()
    print("System shut down cleanly. Goodbye!")

if __name__ == "__main__":
    main()
