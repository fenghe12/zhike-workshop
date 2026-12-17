# M3 deterministic dynamic courseware capture

The recording process advances an injected JavaScript clock, issues a CDP
`HeadlessExperimental.beginFrame`, decodes the returned PNG for pixel telemetry,
and writes that exact PNG to FFmpeg with backpressure. Recording wall time can
increase under CPU load. Encoded frame time remains 30fps.

All runtime paths are explicitly configured by `runtime-env.sh`. The server
runtime is `/root/fh2/smartcourse/v2-runtime/m3-dynamic-capture`. Python, Node,
browser binaries and shared libraries are copied or installed into this directory.
Dependency origins and versions are recorded in `dependency-migration.json`.
Original environments and existing course outputs remain available for reading.
FFmpeg is explicitly pinned to the copied static 7.0.2 build, which supports
the specified `-vsync cfr` interface. FFmpeg 9.1 rejects that removed option;
the initial failed acceptance log is retained in the runtime's logs directory.

## CDP time units and browser capability

The protocol defines `frameTimeTicks` and `interval` in milliseconds. Each frame
uses `originMs + frame * 1000/30` and `interval: 1000/30`. The request's `1/30`
second interval is converted to protocol milliseconds. Reference:
https://chromedevtools.github.io/devtools-protocol/tot/HeadlessExperimental/

The configured Chromium executable must implement BeginFrameControl. Its path
is explicit in `SMARTCOURSE_CHROMIUM`. Capture errors propagate; there is no
alternative screenshot or real time recording path. Chromium Headless Shell
is selected explicitly for this CDP interface. Launch arguments include
`--headless=new`, `--hide-scrollbars`, `--enable-webgl`,
`--enable-begin-frame-control` and `--run-all-compositor-stages-before-draw`.

## Recording

Serve `demo_slides/robot_hop_demo.html` with the persistent runtime's
`fonts/cjk.otf` exposed at `fonts/cjk.otf`. The acceptance fixture creates that
HTTP server and copies the two assets into the runtime artifact directory.

```sh
source backend/smartcourse/tools/deterministic_web_recorder/runtime-env.sh
"$SMARTCOURSE_NODE" backend/smartcourse/tools/deterministic_web_recorder/record_slide.mjs \
  --url http://127.0.0.1:PORT/robot_hop_demo.html \
  --duration-sec 15 --fps 30 \
  --cues-json /PERSISTENT/PATH/cues.json \
  --output-mp4 /PERSISTENT/PATH/robot.mp4 \
  --telemetry-json /PERSISTENT/PATH/robot.telemetry.json
```

Cue JSON is an array of `{ "timeSec": 4.333, "cueId": "robot_jump_1", "payload": {} }`.
Cue times map to the nearest output frame. The cue is dispatched before stepping
that frame. Pages listen for `smartcourse:cue`; `event.detail` contains `cueId`,
`payload` and the scheduled virtual `timeMs`. Pages set `window.__SC_READY=true`
when their business assets are ready. Network, fonts, image decode and video
decode errors block capture.
Video HTTP sources must support seekable byte ranges. The acceptance server
uses `range_http.py` to return actual HTTP 206 ranges. An unavailable seek range
or a seek returning a different time raises an explicit recording error.

`Date`, `performance.now`, timers and rAF advance only through `__SC_STEP_TO`.
CSS animations are paused and positioned explicitly. Video elements are paused
and seeked to their virtual positions before a screenshot is requested. This
implementation controls the main document's animations; business content must
use that clock and avoid independent workers or external live data.

## Pipeline integration

Each timeline page can declare a `visual_track` with `track_type` and
`image_path`, `video_path`, or a dynamic `url` plus `cues`. Track types are
`static_slide`, `manim_animation`, `dynamic_web_capture`, and
`native_office_animation`. Explicit mixed tracks use one final FFmpeg encode
with the actual audio, avatars and subtitle filter. Unmarked static timelines
keep the existing composition entry point.

Native Office timing nodes and per-slide MP4/GIF relationships are inspected
before cache reuse or raster rendering. Such pages need an executable named by
`SMARTCOURSE_OFFICE_ANIMATION_EXPORTER`. The exporter receives `--pptx`,
`--slide-number`, `--duration-sec`, `--fps 30`, `--width 1920`, `--height 1080`
and `--output-mp4`. Missing exporters raise `DynamicExportUnavailableError`.
Exporter outputs undergo the same dimensions, frame count and PTS validation.

## Remote acceptance

```sh
source backend/smartcourse/tools/deterministic_web_recorder/runtime-env.sh
export PYTHONPATH="$PWD/backend/smartcourse"
"$SMARTCOURSE_M3_RUNTIME/python/bin/python" -B \
  backend/smartcourse/tools/deterministic_web_recorder/run_acceptance.py
```

T4-01/02/03/04/06/07/08/09 implement the requested real media checks. T4-05
additionally tests the clock, cancellation, nested timers, intervals, CSS
animation time and real video seeking. The receipt remains FAILED while any
check fails, visual review is pending, or local artifact synchronization has
not been verified. Pixel MAD uses decoded RGB/BGR channel values from 0 to 255;
the reproducibility threshold 0.5/255 corresponds to MAD 0.5 in this scale.
