# Architecture

SIGNA has four runtime areas:

1. An ESP32 camera/microphone/speaker device provides video, audio capture, and optional network audio playback.
2. The Python service in `backend/web_app` exposes the local HTTP API through `ThreadingHTTPServer`.
3. The recognition runtime loads the configured 19-label model, MediaPipe hand/pose tasks, and the MiVOLO/YOLO age pipeline. It composes supported gloss sequences into reviewed English sentences.
4. The React frontend calls same-origin JSON endpoints and presents recognition, speech, sentence editing, and sharing controls. The PySide6 desktop shell uses the same local service.

The recognition frame path is camera input → MediaPipe landmarks → classifier/stability gate → sentence composer → text and optional speech output. Age calibration is a separate bounded runtime step; it does not change the model artifact.

The reorganisation changes only file locations and the references required to reach them.
