# guadalajara

desktop tool for screen capture, video frame extraction, bounding-box annotation, yolo training, and real-time target tracking on windows.

## requirements

- windows 10 or 11 (64-bit)
- python 3.12 (only needed to run from source or build the `.exe`)
- nvidia gpu recommended for fast cuda 12.8 detection and training

## quick start

run `compile.bat` once to set up everything automatically:

1. creates `.venv` with python 3.12
2. installs all dependencies from `requirements.txt` (including pytorch cuda 12.8)
3. builds `guadalajara.exe` and `_internal/` in the project root
4. cleans temporary `build/` and `dist/` folders

then launch the app with `guadalajara.exe` or `guadalajara.bat`.

### manual setup (from source)

```powershell
python -m venv .venv
.venv\scripts\python -m pip install --upgrade pip
.venv\scripts\pip install -r requirements.txt
.venv\scripts\pythonw app.py
```

base weights such as `yolo11n.pt` are downloaded automatically by ultralytics on first training.

### launch options

open directly on the trigger tab for a specific profile:

```powershell
guadalajara.bat --profile my_profile
```

if the target game runs as administrator, right-click `guadalajara.exe` (or `guadalajara.bat`) and select run as administrator so windows allows global hotkeys and mouse input.

## usage tutorial

### 1. create a profile and classes

open the `profile` tab.

- click `new` and name your profile (one profile per game or use case).
- add one or more classes in the table (for example: `apple`, then `stem`).
- optionally set a `parent` class (for example: `stem` contained in `apple`). during tracking, the tool prioritizes targets inside a detected parent and falls back to the learned relative offset if only the parent is visible.
- choose the `target class` to aim at.

class order defines the drawing order in quick annotation mode (put parent classes first).

### 2. extract frames from a video (optional)

open the `deframer` tab.

- link the target profile in the top-right pill.
- drop a video file (`.mp4`, `.mkv`, `.avi`, `.mov`, `.webm`, etc.) or click the drop zone to browse.
- set `frames to keep` and optional `near-duplicates` threshold (0 disables filtering; 2–5 works well for static scenes).
- click `extract video`.
- click frames you want to discard (they highlight red) and press `delete`.
- click `send to profile and annotate →` to move the kept frames into your dataset.

### 3. annotate images

open the `annotation` tab.

- import files with `load images…`, `load folder…`, `screen capture`, or `ctrl+v` from the clipboard.
- draw boxes by dragging left-click; resize edges; right-click or press `delete`/`x` to remove a box.
- use `quick mode` to step through each class in order and auto-advance to the next image.
- once you have a trained model, use `auto annotate` to let it label remaining images automatically, then confirm any images marked empty.

shortcuts:

- `1-9`: select class (or reassign selected box)
- `enter`: validate and move forward
- `a` / `d` or left / right arrows: previous / next image
- `n`: next unvalidated image
- `p`: pre-annotate current image with the active model
- `space`: mark current class absent in quick mode
- `backspace` / `ctrl+z`: undo last step
- `f`: fit image to view
- mouse wheel: zoom · middle-click drag: pan

### 4. train a model

open the `model` tab.

- annotate at least 10 images (100+ boxes per class is recommended for reliable detection).
- give your model a name (or use the suggested name) and pick a base model (`yolo11n.pt`, `yolo11s.pt`, `yolo11m.pt`, `yolo26n.pt`, `yolo26s.pt`).
- configure `epochs`, `batch`, and `workers` (note: in compiled `.exe` mode, `workers` is automatically forced to `0` for stability).
- click `train` and let training complete.
- compare trained models by `map50` quality in the list, activate the best one, and repeat the annotate → auto-label → review → retrain loop to improve accuracy.

### 5. configure and run the trigger

open the `trigger` tab (it links independently so you can run one profile while editing another).

- pick the `profile to run` and active `model`.
- check the `before launching` checklist and fix any red items.
- configure hotkeys (`trigger key`, `start / stop`, `dataset capture`) by clicking each button and pressing the desired key or mouse button (`esc` cancels).
- choose a trigger `mode`: `continuous tracking`, `hold`, `toggle`, or `once`.
- choose capture `zone` (`full screen` or faster `fov` square around the crosshair), `monitor`, and `min confidence`.
- tune aiming under `aim & calibration`:
  - `mode`: `auto` detects game (center + relative mouse) vs desktop (cursor + absolute move).
  - `smoothing`: fraction of distance moved per frame (lower = smoother).
  - `max step`: maximum pixel step per frame.
  - `sensitivity`: mouse counts per screen pixel in games (lower if overshooting, raise if lagging behind).
  - `deadzone`: pixel radius around the target where movement stops.
- click `test detection on screen (in 3 s)` or toggle `live preview` to verify detections without moving the mouse.
- click `start` (or press your start/stop hotkey, default `f8`). if capture looks black, switch the game from exclusive fullscreen to borderless windowed mode.

## project structure

- `app.py`: entry point
- `guadalajara/`: core backend (capture, detection, runtime, trainer, deframer, hotkeys, mouse, profiles)
- `guadalajara/ui/`: pyside6 interface
- `assets/`: app icon and ui svg icons
- `compile.bat`: installs dependencies and builds `guadalajara.exe`
- `guadalajara.bat`: launches the exe or source environment
- `guadalajara.spec`: pyinstaller build configuration
- `requirements.txt`: python dependencies (pytorch cuda 12.8 pinned)

user data (`profiles/`), trained weights (`*.pt`), virtual environment (`.venv/`), logs (`guadalajara.log`), and compiled binaries (`guadalajara.exe`, `_internal/`) are ignored by `.gitignore`.
