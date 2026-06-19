// DOM Elements
const video = document.getElementById('webcam');
const canvas = document.getElementById('overlay');
const ctx = canvas.getContext('2d');
const placeholder = document.getElementById('placeholder');
const placeholderText = document.getElementById('placeholder-text');
const btnToggle = document.getElementById('btn-toggle');
const cameraSelect = document.getElementById('camera-select');
const apiInput = document.getElementById('api-url');
const ttsToggle = document.getElementById('tts-toggle');
const scanIntervalInput = document.getElementById('scan-interval');
const scanIntervalVal = document.getElementById('scan-interval-val');
const backendStatus = document.getElementById('backend-status');
const profilesCount = document.getElementById('profiles-count');
const allowedClassesCount = document.getElementById('allowed-classes-count');
const logsContainer = document.getElementById('logs-container');
const btnClearLogs = document.getElementById('btn-clear-logs');
const fpsCounter = document.getElementById('fps-counter');

// State Variables
let stream = null;
let isActive = false;
let analysisIntervalId = null;
let lastFrameTime = performance.now();
let fpsArray = [];
let backendOnline = false;

// Configurable options
let scanInterval = parseInt(scanIntervalInput.value);
let lastAnnounced = {}; // Cooldown map for TTS announcements (10 seconds)
const ANNOUNCE_COOLDOWN = 10000; // 10s in ms

// Face Tracking & Stability state (3s persistence)
let faceTracks = [];
const DISTANCE_THRESHOLD = 80; // pixels
const PERSISTENCE_TIMEOUT = 3000; // 3 seconds in ms

// Off-screen canvas for frame extraction
const captureCanvas = document.createElement('canvas');
const captureCtx = captureCanvas.getContext('2d');

// Initialize events
window.addEventListener('DOMContentLoaded', () => {
    checkBackendHealth();
    setInterval(checkBackendHealth, 5000); // Check backend connection every 5s
    
    btnToggle.addEventListener('click', toggleScanner);
    btnClearLogs.addEventListener('click', clearLogs);
    
    scanIntervalInput.addEventListener('input', (e) => {
        scanInterval = parseInt(e.target.value);
        scanIntervalVal.textContent = `${scanInterval}ms`;
        if (isActive) {
            restartScannerLoop();
        }
    });

    // Populate cameras list
    navigator.mediaDevices.enumerateDevices()
        .then(devices => {
            const videoDevices = devices.filter(device => device.kind === 'videoinput');
            videoDevices.forEach((device, index) => {
                const option = document.createElement('option');
                option.value = device.deviceId;
                option.textContent = device.label || `Camera ${index + 1}`;
                cameraSelect.appendChild(option);
            });
        })
        .catch(err => {
            console.error('Error listing cameras:', err);
            addLogEntry('[SYSTEM] Error enumerating camera devices.', 'system');
        });
        
    cameraSelect.addEventListener('change', () => {
        if (isActive) {
            stopCamera();
            startCamera();
        }
    });
});

// Check FastAPI Server Connection
async function checkBackendHealth() {
    const baseUrl = apiInput.value.trim();
    try {
        const response = await fetch(`${baseUrl}/`, { method: 'GET' });
        if (response.ok) {
            const data = await response.json();
            backendStatus.textContent = 'ONLINE';
            backendStatus.className = 'status-value status-online';
            profilesCount.textContent = data.loaded_faces;
            allowedClassesCount.textContent = data.allowed_classes.length;
            backendOnline = true;
        } else {
            setBackendOffline();
        }
    } catch (e) {
        setBackendOffline();
    }
}

function setBackendOffline() {
    backendStatus.textContent = 'OFFLINE';
    backendStatus.className = 'status-value status-offline';
    profilesCount.textContent = '0';
    allowedClassesCount.textContent = '0';
    backendOnline = false;
}

// Log Writer
function addLogEntry(text, type = 'default') {
    const timestamp = new Date().toLocaleTimeString();
    const entry = document.createElement('div');
    entry.className = `log-entry ${type}`;
    entry.textContent = `[${timestamp}] ${text}`;
    logsContainer.appendChild(entry);
    logsContainer.scrollTop = logsContainer.scrollHeight;
    
    // Limit to last 50 entries
    while (logsContainer.children.length > 50) {
        logsContainer.removeChild(logsContainer.firstChild);
    }
}

function clearLogs() {
    logsContainer.innerHTML = '';
    addLogEntry('[SYSTEM] Logs cleared.', 'system');
}

// Toggle Start/Stop Scanning
async function toggleScanner() {
    if (isActive) {
        stopScanner();
    } else {
        await startScanner();
    }
}

async function startScanner() {
    if (!backendOnline) {
        alert("Warning: Backend is offline. Please make sure your FastAPI app is running before initializing scanner.");
        addLogEntry('[SYSTEM] Start scanner cancelled: Backend is offline.', 'system');
        return;
    }
    
    addLogEntry('[SYSTEM] Initializing camera...', 'system');
    placeholderText.textContent = "Requesting webcam permissions...";
    
    const started = await startCamera();
    if (started) {
        isActive = true;
        btnToggle.textContent = 'Terminate Scanner';
        btnToggle.className = 'btn btn-danger';
        placeholder.style.display = 'none';
        addLogEntry('[SYSTEM] Scanner initialized successfully.', 'system');
        
        // Start processing loop
        restartScannerLoop();
    }
}

function stopScanner() {
    isActive = false;
    btnToggle.textContent = 'Initialize Scanner';
    btnToggle.className = 'btn btn-primary';
    placeholder.style.display = 'flex';
    placeholderText.textContent = 'Camera stream is inactive. Click "Initialize Scanner" to start.';
    
    stopCamera();
    clearOverlay();
    
    if (analysisIntervalId) {
        clearInterval(analysisIntervalId);
        analysisIntervalId = null;
    }
    
    addLogEntry('[SYSTEM] Scanner deactivated.', 'system');
    fpsCounter.textContent = 'FPS: --';
}

// Camera controls
async function startCamera() {
    const constraints = {
        video: {
            deviceId: cameraSelect.value ? { exact: cameraSelect.value } : undefined,
            width: { ideal: 640 },
            height: { ideal: 480 }
        }
    };
    
    try {
        stream = await navigator.mediaDevices.getUserMedia(constraints);
        video.srcObject = stream;
        
        // Resize canvas to match display size once video stream metadata is loaded
        video.onloadedmetadata = () => {
            adjustCanvasSize();
        };
        
        return true;
    } catch (err) {
        console.error('Error accessing webcam:', err);
        placeholderText.textContent = `Error: ${err.message}. Please verify permissions and camera connection.`;
        addLogEntry(`[SYSTEM] Camera access failed: ${err.message}`, 'system');
        return false;
    }
}

function stopCamera() {
    if (stream) {
        stream.getTracks().forEach(track => track.stop());
        stream = null;
    }
    video.srcObject = null;
}

function adjustCanvasSize() {
    canvas.width = video.clientWidth;
    canvas.height = video.clientHeight;
}

window.addEventListener('resize', adjustCanvasSize);

function restartScannerLoop() {
    if (analysisIntervalId) {
        clearInterval(analysisIntervalId);
    }
    analysisIntervalId = setInterval(captureAndAnalyze, scanInterval);
}

// Frame analysis pipeline
async function captureAndAnalyze() {
    if (!isActive || !stream || video.readyState !== video.HAVE_ENOUGH_DATA) return;
    
    // 1. Draw webcam frame onto the off-screen capture canvas
    captureCanvas.width = video.videoWidth;
    captureCanvas.height = video.videoHeight;
    captureCtx.drawImage(video, 0, 0, captureCanvas.width, captureCanvas.height);
    
    // 2. Extract base64 image data (JPEG format, 0.7 quality to limit size)
    const base64Image = captureCanvas.toDataURL('image/jpeg', 0.7);
    
    // 3. Post to backend API
    const baseUrl = apiInput.value.trim();
    try {
        const response = await fetch(`${baseUrl}/process`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ image: base64Image })
        });
        
        if (response.ok) {
            const data = await response.json();
            renderDetections(data);
            calculateFPS();
        } else {
            const errData = await response.json();
            console.error('Backend process failed:', errData);
        }
    } catch (err) {
        console.error('Failed to communicate with processing backend:', err);
        addLogEntry('[SYSTEM] Communication error with backend API.', 'system');
    }
}

// Draw overlays and trigger voice announcements
function renderDetections(data) {
    clearOverlay();
    
    const scaleX = canvas.width / data.width;
    const scaleY = canvas.height / data.height;
    
    // A. Draw YOLO Objects (excluding person tags, which are drawn via faces)
    data.objects.forEach(obj => {
        if (obj.class === 'person') return; // Handled separately by Face Recognition
        
        const [x1, y1, x2, y2] = obj.box;
        const width = (x2 - x1) * scaleX;
        const height = (y2 - y1) * scaleY;
        const px = x1 * scaleX;
        const py = y1 * scaleY;
        
        // Draw bounding box (HUD Blue)
        ctx.strokeStyle = 'hsl(184, 100%, 50%)';
        ctx.lineWidth = 2;
        ctx.strokeRect(px, py, width, height);
        
        // Label
        ctx.fillStyle = 'rgba(6, 7, 11, 0.8)';
        ctx.fillRect(px, py - 20, ctx.measureText(obj.class.toUpperCase()).width + 45, 20);
        ctx.fillStyle = 'hsl(184, 100%, 50%)';
        ctx.font = `bold 10px ${getComputedStyle(document.body).getPropertyValue('--font-mono')}`;
        ctx.fillText(`${obj.class.toUpperCase()} ${(obj.confidence * 100).toFixed(0)}%`, px + 5, py - 6);
        
        // Add to log and speak
        announceItem(obj.class, `${obj.class} detected`, 'detected');
    });
    
    // B. Face recognition with 3s stability tracking
    const currentTime = Date.now();
    let updatedTracks = [];
    
    data.faces.forEach(face => {
        // [top, right, bottom, left]
        const [top, right, bottom, left] = face.box;
        
        // Calculate center for distance association
        const faceCenter = {
            x: ((left + right) / 2) * scaleX,
            y: ((top + bottom) / 2) * scaleY
        };
        
        // Find best match in current tracks
        let bestTrack = null;
        let bestDist = Infinity;
        
        faceTracks.forEach(track => {
            const trackCenter = {
                x: (track.box.left + track.box.right) / 2,
                y: (track.box.top + track.box.bottom) / 2
            };
            
            const dist = Math.sqrt(Math.pow(faceCenter.x - trackCenter.x, 2) + Math.pow(faceCenter.y - trackCenter.y, 2));
            if (dist < DISTANCE_THRESHOLD && dist < bestDist) {
                bestDist = dist;
                bestTrack = track;
            }
        });
        
        let identity = face.name;
        let confidence = face.confidence;
        let age = face.age;
        let role = face.role;
        let isKnown = (identity !== 'Unknown');
        
        if (bestTrack) {
            // Found a track!
            if (isKnown) {
                // Update track with latest known info
                bestTrack.identity = identity;
                bestTrack.confidence = confidence;
                bestTrack.age = age;
                bestTrack.role = role;
                bestTrack.lastKnownMatchTime = currentTime;
            } else {
                // Currently unknown. Check if we can retain previous identity
                const elapsedSinceLastMatch = currentTime - bestTrack.lastKnownMatchTime;
                if (elapsedSinceLastMatch <= PERSISTENCE_TIMEOUT && bestTrack.identity !== 'Unknown') {
                    // Retain identity
                    identity = bestTrack.identity;
                    confidence = bestTrack.confidence;
                    age = bestTrack.age;
                    role = bestTrack.role;
                } else {
                    bestTrack.identity = 'Unknown';
                    bestTrack.confidence = 0;
                    bestTrack.age = null;
                    bestTrack.role = null;
                }
            }
            
            bestTrack.box = { top: top * scaleY, right: right * scaleX, bottom: bottom * scaleY, left: left * scaleX };
            bestTrack.lastSeen = currentTime;
            
            updatedTracks.push(bestTrack);
            faceTracks = faceTracks.filter(t => t.id !== bestTrack.id);
        } else {
            // New track
            const newTrack = {
                id: Math.random().toString(36).substr(2, 9),
                box: { top: top * scaleY, right: right * scaleX, bottom: bottom * scaleY, left: left * scaleX },
                identity: identity,
                confidence: confidence,
                age: age,
                role: role,
                lastSeen: currentTime,
                lastKnownMatchTime: isKnown ? currentTime : 0
            };
            updatedTracks.push(newTrack);
        }
    });
    
    // Retain tracks not seen in current frame if they were seen in the last 1.0 second
    faceTracks.forEach(track => {
        if (currentTime - track.lastSeen <= 1000) {
            updatedTracks.push(track);
        }
    });
    
    faceTracks = updatedTracks;
    
    // C. Draw tracked faces
    faceTracks.forEach(track => {
        const isKnown = (track.identity !== 'Unknown');
        const color = isKnown ? 'hsl(142, 76%, 50%)' : 'hsl(352, 90%, 60%)';
        const type = isKnown ? 'recognized' : 'unknown';
        
        const left = track.box.left;
        const top = track.box.top;
        const width = track.box.right - track.box.left;
        const height = track.box.bottom - track.box.top;
        
        // Draw Box
        ctx.strokeStyle = color;
        ctx.lineWidth = 2;
        ctx.strokeRect(left, top, width, height);
        
        // Info panel overlay
        ctx.fillStyle = 'rgba(6, 7, 11, 0.85)';
        ctx.fillRect(left, top + height + 5, Math.max(width, 160), isKnown ? 80 : 30);
        
        ctx.fillStyle = color;
        ctx.font = `bold 11px ${getComputedStyle(document.body).getPropertyValue('--font-mono')}`;
        
        if (isKnown) {
            ctx.fillText(`Name: ${track.identity}`, left + 8, top + height + 20);
            ctx.fillText(`Confidence: ${track.confidence.toFixed(0)}%`, left + 8, top + height + 36);
            ctx.fillText(`Age: ${track.age}`, left + 8, top + height + 52);
            ctx.fillText(`Role: ${track.role}`, left + 8, top + height + 68);
            
            // Speak name
            announceItem(`person:${track.identity}`, `${track.identity} detected`, type);
        } else {
            ctx.fillText('UNKNOWN PERSON', left + 8, top + height + 20);
            announceItem('person:Unknown', 'Unknown person detected', type);
        }
    });
}

function clearOverlay() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
}

// Speak announcements via browser Web Speech API
function announceItem(key, speakText, logType) {
    const currentTime = Date.now();
    if (!lastAnnounced[key] || (currentTime - lastAnnounced[key] > ANNOUNCE_COOLDOWN)) {
        lastAnnounced[key] = currentTime;
        
        // Write to GUI log
        addLogEntry(speakText, logType);
        
        // Play TTS speech if toggled active
        if (ttsToggle.checked && 'speechSynthesis' in window) {
            const utterance = new SpeechSynthesisUtterance(speakText);
            utterance.rate = 1.0;
            // Select default English voice if possible
            const voices = window.speechSynthesis.getVoices();
            const englishVoice = voices.find(voice => voice.lang.includes('en'));
            if (englishVoice) utterance.voice = englishVoice;
            
            window.speechSynthesis.speak(utterance);
        }
    }
}

// FPS utility
function calculateFPS() {
    const now = performance.now();
    const delta = now - lastFrameTime;
    lastFrameTime = now;
    
    const fps = Math.round(1000 / delta);
    fpsArray.push(fps);
    if (fpsArray.length > 10) fpsArray.shift();
    
    const avgFps = Math.round(fpsArray.reduce((a, b) => a + b, 0) / fpsArray.length);
    fpsCounter.textContent = `FPS: ${avgFps}`;
}
