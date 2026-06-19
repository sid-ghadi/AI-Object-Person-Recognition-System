import os
import cv2
import json
import base64
import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from ultralytics import YOLO
import face_recognition

app = FastAPI(title="AI Object & Person Recognition API")

# Enable CORS so the Vercel frontend can call this backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global variables for models and face database
yolo_model = None
known_face_encodings = []
known_face_metadata = []

# Allowed classes to detect (Ignore all other classes)
ALLOWED_CLASSES = {"person", "cell phone", "laptop", "bottle", "chair", "book", "keyboard", "mouse"}

class ImagePayload(BaseModel):
    image: str  # Base64 encoded image (can start with data:image/jpeg;base64,...)

def load_face_database():
    """Loads known face images and metadata from person_data.json and the known_faces folder."""
    global known_face_encodings, known_face_metadata
    known_face_encodings = []
    known_face_metadata = []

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
            image = face_recognition.load_image_file(image_path)
            encodings = face_recognition.face_encodings(image)
            if len(encodings) > 0:
                known_face_encodings.append(encodings[0])
                known_face_metadata.append(details)
                print(f"[Success] Loaded face for {details['name']} ({details['role']})")
            else:
                print(f"[Warning] No face found in image '{image_path}'. Skipping.")
        except Exception as e:
            print(f"[Error] Failed to process image '{image_path}': {e}")
            
    print(f"Loaded {len(known_face_encodings)} known face(s) successfully.\n")

@app.on_event("startup")
def startup_event():
    global yolo_model
    # Load face database
    load_face_database()
    # Load YOLOv8 model
    print("Loading YOLOv8 model...")
    try:
        yolo_model = YOLO("yolov8n.pt")
        print("YOLOv8 model loaded successfully.")
    except Exception as e:
        print(f"[Error] Failed to load YOLOv8 model: {e}")

@app.get("/")
def read_root():
    return {
        "status": "online",
        "loaded_faces": len(known_face_encodings),
        "allowed_classes": list(ALLOWED_CLASSES)
    }

@app.post("/process")
def process_frame(payload: ImagePayload):
    global yolo_model, known_face_encodings, known_face_metadata
    
    if yolo_model is None:
        raise HTTPException(status_code=500, detail="YOLOv8 model is not loaded yet.")

    try:
        # 1. Decode base64 image
        header, encoded = payload.image.split(",", 1) if "," in payload.image else ("", payload.image)
        image_bytes = base64.b64decode(encoded)
        nparr = np.frombuffer(image_bytes, np.uint8)
        frame = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        
        if frame is None:
            raise ValueError("Decoded frame is empty or invalid image format")
            
        height, width, _ = frame.shape
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid image data: {str(e)}")

    detected_objects = []
    detected_faces = []
    person_detected = False

    # 2. Run YOLOv8 Object Detection
    yolo_results = yolo_model(frame, verbose=False)
    for result in yolo_results:
        boxes = result.boxes
        for box in boxes:
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            confidence = float(box.conf[0])
            class_id = int(box.cls[0])
            class_name = yolo_model.names[class_id]

            if class_name in ALLOWED_CLASSES:
                if class_name == "person":
                    person_detected = True

                detected_objects.append({
                    "class": class_name,
                    "confidence": confidence,
                    "box": [x1, y1, x2, y2]
                })

    # 3. Run Face Recognition if a person is in the frame
    if person_detected:
        # Convert to RGB for face_recognition
        rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        
        # Find all face locations and encodings
        face_locations = face_recognition.face_locations(rgb_frame)
        face_encodings = face_recognition.face_encodings(rgb_frame, face_locations)

        for face_box, face_encoding in zip(face_locations, face_encodings):
            top, right, bottom, left = face_box
            name = "Unknown"
            age = None
            role = None
            confidence = 0.0
            
            # Compare face encoding with database
            if len(known_face_encodings) > 0:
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
                        confidence = (1.0 - (best_dist_val / 1.2)) * 100

            detected_faces.append({
                "name": name,
                "confidence": confidence,
                "age": age,
                "role": role,
                "box": [top, right, bottom, left]  # top, right, bottom, left
            })

    return {
        "width": width,
        "height": height,
        "objects": detected_objects,
        "faces": detected_faces
    }
