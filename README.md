# AI Object and Person Recognition System

A beginner-friendly Python computer vision application that performs real-time object detection and face recognition on your laptop's webcam. 

This project uses:
*   **OpenCV** for camera feed capture and on-screen overlays.
*   **YOLOv8** (by Ultralytics) for general object detection (e.g., cell phones, cups, chairs, etc.).
*   **face_recognition** (based on `dlib`) for comparing faces against a local database.
*   **pyttsx3** for non-blocking voice notifications.

---

## Features

1.  **Targeted Object Detection & Filtering**: Uses the lightweight YOLOv8 Nano model to identify objects, restricted only to requested classes: `person`, `cell phone`, `laptop`, `bottle`, `chair`, `book`, `keyboard`, and `mouse`. All other classes are ignored to prevent visual clutter.
2.  **Stabilized Face Recognition**:
    *   **Face Tracking**: Tracks face positions across frames using spatial center-distance mapping, keeping box coordinates stable.
    *   **Identity Persistence**: If a face matches a known person (e.g., Siddhesh Ghadi) and then temporarily drops to "Unknown" due to lighting/angle, the script holds the recognized identity for **3.0 seconds** before reverting.
3.  **Local Database**: A simple JSON-based database (`person_data.json`) paired with image files inside the `known_faces/` folder.
4.  **Premium Overlay HUD**:
    *   Draws blue bounding boxes for general objects with classification confidence (e.g., `LAPTOP 92%`).
    *   Draws green face boxes for recognized matches containing **Name**, **Face Match Confidence**, **Age**, and **Role**.
    *   Draws red face boxes and overlay "Unknown Person" for unmapped faces.
5.  **Non-Blocking Text-to-Speech**: Announces detected objects and people's names via speech. It runs on a background thread so the video stream remains smooth, and uses a 10-second cooldown so it doesn't repeat the same object continuously.

---

## File Structure

```text
├── known_faces/          # Folder containing JPEG/PNG images of known individuals
│   └── ghadi.png         # Example face image
├── main.py               # Main application entry point and webcam loop
├── person_data.json      # Local database mapping face images to metadata
├── requirements.txt      # Python dependencies
└── README.md             # Setup and usage guide
```

---

## Installation and Setup

### Prerequisites
*   **Windows OS** (this setup script is pre-configured for Windows).
*   **Python 3.10** (Make sure Python 3.10 is installed. If not, follow instructions below).

### Step-by-Step Installation

1.  **Open PowerShell or Command Prompt** in this project directory.

2.  **Create a Virtual Environment**:
    Create an isolated virtual environment (named `venv`) to prevent package conflicts:
    ```powershell
    py -3.10 -m venv venv
    ```

3.  **Activate the Virtual Environment**:
    ```powershell
    .\venv\Scripts\activate
    ```

4.  **Install the Dependencies**:
    Install all required packages from `requirements.txt`.
    
    *Note: We use a precompiled `dlib` wheel direct download URL in `requirements.txt` because compiling the standard `dlib` library on Windows requires Microsoft Visual Studio C++ build tools and CMake. The precompiled wheel allows you to install `face_recognition` immediately!*
    
    ```powershell
    pip install -r requirements.txt
    ```

---

## How to Run the Application

1.  Ensure your laptop webcam is not in use by other applications (like Zoom, Teams, or browser tabs).
2.  Ensure you have activated the virtual environment:
    ```powershell
    .\venv\Scripts\activate
    ```
3.  Run the main script:
    ```powershell
    python main.py
    ```
4.  A camera window titled **"AI Object & Person Recognition System"** will appear.
5.  To exit the application, click on the video window and press the **`q`** key on your keyboard.

---

## How to Add New People to the Database

Adding new faces is simple:

1.  **Take a Photo**: Capture a clear, front-facing photo of the person. Crop it so their face is clearly visible (passport style works best).
2.  **Save the Image**: Place the image file in the `known_faces/` folder (e.g., `jane_doe.jpg` or `jane_doe.png`).
3.  **Update the Database**: Open `person_data.json` in a text editor and add a new entry mapping the filename to their details:
    ```json
    "jane_doe.jpg": {
      "name": "Jane Doe",
      "age": 28,
      "role": "Lead Architect"
    }
    ```
4.  Restart `main.py`. The application will automatically load the new face!

---

## Controls and Usage Details

*   **Exit**: Click on the video feed window and press **`q`** to safely release the camera and close the TTS engine.
*   **FPS Optimization**: Face recognition is computationally heavy. To maximize performance, `main.py` is configured to run face detection once every 3 frames instead of every frame, using cached coordinates in between. You can adjust this by changing the `face_check_interval` variable in `main.py`.
*   **Speech Cooldown**: Objects and names are spoken once every 10 seconds. You can adjust this by changing `SPEECH_COOLDOWN` at the top of `main.py`.

