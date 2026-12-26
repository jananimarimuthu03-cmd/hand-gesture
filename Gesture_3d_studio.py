
import os
import re
import json
import base64
from io import BytesIO

from flask import Flask, request, jsonify, render_template_string, send_file
from google import genai
from PIL import Image

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

# Store the most recently generated model in server memory.
LAST_MODEL = None

HTML = r"""
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Gesture 3D Studio</title>

<style>
* { box-sizing: border-box; }

body {
    margin: 0;
    background: #11110f;
    color: #f3eee4;
    font-family: Arial, sans-serif;
}

header {
    padding: 20px 28px;
    background: #1c1b18;
    border-bottom: 1px solid #796343;
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
}

.logo {
    font-size: 23px;
    font-weight: bold;
    color: #d6b779;
    letter-spacing: 2px;
}

.tagline {
    color: #aaa18f;
    font-size: 12px;
}

main {
    max-width: 1500px;
    margin: auto;
    padding: 22px;
}

.grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 20px;
}

.panel {
    background: #201f1b;
    border: 1px solid #514630;
    border-radius: 12px;
    padding: 18px;
    min-width: 0;
}

h2 {
    color: #d6b779;
    font-size: 18px;
    margin-top: 0;
}

p { color: #c5bdaf; }

.camera-wrap {
    position: relative;
    width: 100%;
    background: #080808;
    border-radius: 8px;
    overflow: hidden;
    aspect-ratio: 4 / 3;
}

#video, #handCanvas {
    position: absolute;
    width: 100%;
    height: 100%;
    inset: 0;
    object-fit: fill;
    transform: scaleX(-1);
}

#handCanvas { pointer-events: none; }

#drawing {
    width: 100%;
    aspect-ratio: 4 / 3;
    display: block;
    background: #f4f0e8;
    border-radius: 8px;
    cursor: crosshair;
    touch-action: none;
}

#viewer {
    width: 100%;
    height: 390px;
    background: #292721;
    border-radius: 8px;
    overflow: hidden;
}

#viewer canvas {
    display: block;
}

button {
    border: none;
    padding: 10px 14px;
    margin: 5px 3px;
    border-radius: 6px;
    background: #c4a36b;
    color: #17140e;
    font-weight: bold;
    cursor: pointer;
}

button:hover { background: #e1c48c; }

input, select {
    background: #302e28;
    border: 1px solid #806b45;
    color: white;
    padding: 9px;
    border-radius: 5px;
    max-width: 100%;
}

input[type="range"] { vertical-align: middle; }

input[type="color"] {
    width: 45px;
    height: 34px;
    padding: 2px;
}

.controls {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 7px;
    margin-top: 10px;
}

.status {
    color: #d8b978;
    font-size: 13px;
    min-height: 20px;
}

.field {
    display: block;
    margin: 12px 0 5px;
    color: #d8c9aa;
}

#result {
    white-space: pre-wrap;
    word-break: break-word;
    color: #e2d6bd;
    font-size: 13px;
    line-height: 1.6;
}

#apiKey {
    width: 100%;
}

.full {
    grid-column: 1 / -1;
}

.small {
    font-size: 12px;
    color: #9f9789;
}

@media(max-width:850px) {
    .grid { grid-template-columns: 1fr; }
    .full { grid-column: auto; }
    main { padding: 12px; }
}
</style>
</head>

<body>

<header>
    <div class="logo">GESTURE 3D STUDIO</div>
    <div class="tagline">DRAW WITH YOUR HAND. CREATE IN 3D.</div>
</header>

<main>
<div class="grid">

<section class="panel">
    <h2>01 / Hand Gesture Camera</h2>

    <div class="camera-wrap">
        <video id="video" autoplay playsinline muted></video>
        <canvas id="handCanvas" width="640" height="480"></canvas>
    </div>

    <div class="controls">
        <button id="startCamera">Start Camera</button>
        <button id="stopCamera">Stop Camera</button>
    </div>

    <p class="status" id="cameraStatus">Camera is not started.</p>

    <p class="small">
        Raise your index finger and lower your middle finger
        to draw. Other gestures stop drawing.
    </p>
</section>

<section class="panel">
    <h2>02 / Drawing Workspace</h2>

    <canvas id="drawing" width="800" height="600"></canvas>

    <div class="controls">
        <button id="clear">Clear</button>
        <button id="undo">Undo</button>
        <button id="redo">Redo</button>
        <button id="capture">Capture PNG</button>
        <button id="toggleDrawing">Stop Drawing</button>
    </div>

    <div class="controls">
        <label>Colour</label>
        <input type="color" id="colour" value="#252525">

        <label>Brush</label>
        <input type="range" id="brush" min="2" max="30" value="6">
        <span id="brushValue">6</span>
    </div>

    <p class="small">
        You can also draw with your mouse.
        Camera drawing and mouse drawing are both supported.
    </p>
    <p class="status" id="drawingStatus">Drawing enabled.</p>
</section>

<section class="panel">
    <h2>03 / Gemini AI Recognition</h2>

    <label class="field">Gemini API Key</label>
    <input type="password" id="apiKey"
        placeholder="Paste your Gemini API key here"
        autocomplete="off">

    <div class="controls">
        <button id="analyze">Analyze My Drawing</button>
    </div>

    <p class="status" id="aiStatus">Waiting for drawing.</p>

    <pre id="result">AI results will appear here.</pre>
</section>

<section class="panel">
    <h2>04 / Interactive 3D Viewer</h2>

    <div id="viewer"></div>

    <div class="controls">
        <button id="rotate">Auto Rotate: OFF</button>
        <button id="resetCamera">Reset Camera</button>
        <button id="exportGLB">Download GLB</button>
    </div>

    <p class="status" id="modelStatus">
        Waiting for 3D object generation.
    </p>
</section>

<section class="panel full">
    <h2>05 / Project Information</h2>
    <p>
        Draw an object using your index finger. Gemini analyzes
        the image and returns an estimated object description.
        Three.js then creates an approximate procedural model.
    </p>
    <p class="small">
        3D models are generated estimates, not exact
        reconstructions of the original drawing.
    </p>
</section>

</div>
</main>

<script src="https://cdn.jsdelivr.net/npm/@mediapipe/hands/hands.js"></script>
<script src="https://cdn.jsdelivr.net/npm/@mediapipe/camera_utils/camera_utils.js"></script>

<script type="importmap">
{
  "imports": {
    "three": "https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js",
    "three/addons/": "https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/"
  }
}
</script>

<script type="module">
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFExporter } from "three/addons/exporters/GLTFExporter.js";

const $ = id => document.getElementById(id);

const video = $("video");
const handCanvas = $("handCanvas");
const handCtx = handCanvas.getContext("2d");

const canvas = $("drawing");
const ctx = canvas.getContext("2d");

let stream = null;
let cameraTool = null;
let hands = null;

let drawingEnabled = true;
let paths = [];
let redoPaths = [];
let currentPath = null;
let handActive = false;
let lastPoint = null;

let smoothPoint = null;
let lastTime = 0;
let pointerDrawing = false;
let analysisData = null;

ctx.lineCap = "round";
ctx.lineJoin = "round";

function redraw() {
    ctx.fillStyle = "#f4f0e8";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    for (const path of paths) {
        ctx.strokeStyle = path.color;
        ctx.lineWidth = path.size;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.beginPath();

        path.points.forEach((p, i) => {
            if (i === 0) ctx.moveTo(p.x, p.y);
            else ctx.lineTo(p.x, p.y);
        });

        if (path.points.length === 1) {
            ctx.lineTo(path.points[0].x + 0.1,
                       path.points[0].y + 0.1);
        }

        ctx.stroke();
    }
}

function beginPath(x, y) {
    currentPath = {
        color: $("colour").value,
        size: Number($("brush").value),
        points: [{x, y}]
    };

    paths.push(currentPath);
    redoPaths = [];
    redraw();
}

function addPoint(x, y) {
    if (!currentPath) {
        beginPath(x, y);
        return;
    }

    const previous = currentPath.points[
        currentPath.points.length - 1
    ];

    const distance = Math.hypot(
        x - previous.x,
        y - previous.y
    );

    if (distance < 1.5) return;

    currentPath.points.push({x, y});

    ctx.strokeStyle = currentPath.color;
    ctx.lineWidth = currentPath.size;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    ctx.moveTo(previous.x, previous.y);
    ctx.lineTo(x, y);
    ctx.stroke();
}

function endPath() {
    currentPath = null;
}

$("clear").onclick = () => {
    paths = [];
    redoPaths = [];
    endPath();
    redraw();
};

$("undo").onclick = () => {
    if (paths.length) {
        redoPaths.push(paths.pop());
        endPath();
        redraw();
    }
};

$("redo").onclick = () => {
    if (redoPaths.length) {
        paths.push(redoPaths.pop());
        redraw();
    }
};

$("capture").onclick = () => {
    downloadCanvas();
};

function downloadCanvas() {
    const link = document.createElement("a");
    link.download = "gesture-drawing.png";
    link.href = canvas.toDataURL("image/png");
    link.click();
}

$("brush").oninput = () => {
    $("brushValue").textContent = $("brush").value;
};

$("toggleDrawing").onclick = () => {
    drawingEnabled = !drawingEnabled;
    $("toggleDrawing").textContent =
        drawingEnabled ? "Stop Drawing" : "Start Drawing";
    $("drawingStatus").textContent =
        drawingEnabled ? "Drawing enabled." : "Drawing stopped.";

    if (!drawingEnabled) {
        endPath();
        handActive = false;
    }
};

// Mouse and touch drawing fallback
function canvasPosition(event) {
    const rect = canvas.getBoundingClientRect();

    return {
        x: (event.clientX - rect.left) *
            canvas.width / rect.width,
        y: (event.clientY - rect.top) *
            canvas.height / rect.height
    };
}

canvas.addEventListener("pointerdown", event => {
    if (!drawingEnabled) return;

    pointerDrawing = true;
    canvas.setPointerCapture(event.pointerId);

    const p = canvasPosition(event);
    beginPath(p.x, p.y);
});

canvas.addEventListener("pointermove", event => {
    if (!pointerDrawing || !drawingEnabled) return;

    const p = canvasPosition(event);
    addPoint(p.x, p.y);
});

function stopPointerDrawing() {
    pointerDrawing = false;
    endPath();
}

canvas.addEventListener("pointerup", stopPointerDrawing);
canvas.addEventListener("pointercancel", stopPointerDrawing);

// MediaPipe connections
const CONNECTIONS = [
    [0,1],[1,2],[2,3],[3,4],
    [0,5],[5,6],[6,7],[7,8],
    [5,9],[9,10],[10,11],[11,12],
    [9,13],[13,14],[14,15],[15,16],
    [13,17],[17,18],[18,19],[19,20],
    [0,17]
];

function showHand(landmarks) {
    handCtx.clearRect(0,0,640,480);

    if (!landmarks) return;

    handCtx.strokeStyle = "#d5b46f";
    handCtx.lineWidth = 3;

    for (const [a,b] of CONNECTIONS) {
        handCtx.beginPath();
        handCtx.moveTo(
            landmarks[a].x * 640,
            landmarks[a].y * 480
        );
        handCtx.lineTo(
            landmarks[b].x * 640,
            landmarks[b].y * 480
        );
        handCtx.stroke();
    }

    landmarks.forEach((p, i) => {
        handCtx.beginPath();
        handCtx.arc(p.x*640, p.y*480, i===8?8:4, 0, Math.PI*2);
        handCtx.fillStyle = i===8 ? "#e8bf70" : "#f5eee1";
        handCtx.fill();
    });
}

function onHandResults(results) {
    if (!results.multiHandLandmarks ||
        !results.multiHandLandmarks.length) {

        showHand(null);
        handActive = false;
        smoothPoint = null;
        lastPoint = null;
        endPath();

        $("cameraStatus").textContent = "No hand detected.";
        return;
    }

    const landmarks = results.multiHandLandmarks[0];
    showHand(landmarks);

    // All 21 landmarks are received and displayed.
    // Index fingertip = 8; index PIP = 6.
    // Middle fingertip = 12; middle PIP = 10.
    const indexRaised = landmarks[8].y < landmarks[6].y;
    const middleLowered = landmarks[12].y > landmarks[10].y;

    const active = indexRaised && middleLowered;

    const tip = landmarks[8];

    // Mirror the webcam position for the drawing workspace.
    const raw = {
        x: (1 - tip.x) * canvas.width,
        y: tip.y * canvas.height
    };

    const now = performance.now();

    if (!smoothPoint) {
        smoothPoint = raw;
    } else {
        const alpha = 0.35;
        smoothPoint.x += (raw.x - smoothPoint.x) * alpha;
        smoothPoint.y += (raw.y - smoothPoint.y) * alpha;
    }

    if (active && drawingEnabled) {
        $("cameraStatus").textContent =
            "Drawing gesture detected.";

        if (!handActive) {
            beginPath(smoothPoint.x, smoothPoint.y);
        } else {
            addPoint(smoothPoint.x, smoothPoint.y);
        }

        handActive = true;
    } else {
        $("cameraStatus").textContent =
            "Hand detected. Raise index and lower middle finger to draw.";

        handActive = false;
        endPath();
    }

    lastPoint = now;
}

async function startCamera() {
    try {
        if (stream) return;

        if (!navigator.mediaDevices?.getUserMedia) {
            throw new Error(
                "Camera unavailable. Open this app using localhost or HTTPS."
            );
        }

        $("cameraStatus").textContent = "Requesting camera permission...";

        stream = await navigator.mediaDevices.getUserMedia({
            video: {
                width: {ideal:640},
                height: {ideal:480},
                facingMode:"user"
            },
            audio:false
        });

        video.srcObject = stream;
        await video.play();

        if (!window.Hands || !window.Camera) {
            throw new Error("MediaPipe failed to load. Check internet connection.");
        }

        hands = new Hands({
            locateFile: file =>
                "https://cdn.jsdelivr.net/npm/@mediapipe/hands/" + file
        });

        hands.setOptions({
            maxNumHands:1,
            modelComplexity:1,
            minDetectionConfidence:0.65,
            minTrackingConfidence:0.65
        });

        hands.onResults(onHandResults);

        cameraTool = new Camera(video, {
            onFrame: async () => {
                if (hands && video.readyState >= 2) {
                    await hands.send({image:video});
                }
            },
            width:640,
            height:480
        });

        cameraTool.start();

        $("cameraStatus").textContent = "Camera started.";
    } catch(error) {
        $("cameraStatus").textContent =
            "Camera error: " + error.message;

        if (stream) {
            stream.getTracks().forEach(t => t.stop());
            stream = null;
        }
    }
}

async function stopCamera() {
    if (cameraTool) {
        cameraTool.stop();
        cameraTool = null;
    }

    if (stream) {
        stream.getTracks().forEach(t => t.stop());
        stream = null;
    }

    if (hands) {
        await hands.close();
        hands = null;
    }

    video.srcObject = null;
    showHand(null);
    handActive = false;
    smoothPoint = null;
    endPath();

    $("cameraStatus").textContent = "Camera stopped.";
}

$("startCamera").onclick = startCamera;
$("stopCamera").onclick = stopCamera;

// THREE.JS VIEWER
const viewer = $("viewer");

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x292721);

const camera3D = new THREE.PerspectiveCamera(
    45,
    viewer.clientWidth / viewer.clientHeight,
    0.1,
    1000
);

camera3D.position.set(6,5,8);

const renderer = new THREE.WebGLRenderer({
    antialias:true,
    preserveDrawingBuffer:true
});

renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
renderer.setSize(viewer.clientWidth, viewer.clientHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;

viewer.appendChild(renderer.domElement);

scene.add(new THREE.AmbientLight(0xffffff,1.5));

const light = new THREE.DirectionalLight(0xffffff,3);
light.position.set(5,10,7);
light.castShadow = true;
scene.add(light);

const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(40,40),
    new THREE.MeshStandardMaterial({color:0x514b3e})
);

floor.rotation.x = -Math.PI/2;
floor.position.y = -0.03;
floor.receiveShadow = true;
scene.add(floor);

const grid = new THREE.GridHelper(30,30,0x8c7650,0x4a4439);
grid.position.y = 0;
scene.add(grid);

const controls = new OrbitControls(camera3D,renderer.domElement);
controls.enableDamping = true;
controls.target.set(0,1,0);

let model = null;
let autoRotate = false;

function material(color, metalness=0.1) {
    return new THREE.MeshStandardMaterial({
        color: color || "#c4a36b",
        roughness:0.55,
        metalness
    });
}

function addBox(group, w,h,d,x,y,z, mat) {
    const mesh = new THREE.Mesh(
        new THREE.BoxGeometry(w,h,d),
        mat
    );

    mesh.position.set(x,y,z);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    group.add(mesh);
    return mesh;
}

function addCylinder(group, radiusTop, radiusBottom,
                     height, x,y,z, mat, segments=24) {
    const mesh = new THREE.Mesh(
        new THREE.CylinderGeometry(
            radiusTop,radiusBottom,height,segments
        ),
        mat
    );

    mesh.position.set(x,y,z);
    mesh.castShadow = true;
    group.add(mesh);
    return mesh;
}

function addSphere(group, radius,x,y,z,mat) {
    const mesh = new THREE.Mesh(
        new THREE.SphereGeometry(radius,20,16),
        mat
    );

    mesh.position.set(x,y,z);
    mesh.castShadow = true;
    group.add(mesh);
    return mesh;
}

function generateModel(data) {
    if (model) scene.remove(model);

    model = new THREE.Group();

    const category = String(data.category || "other").toLowerCase();

    const main = material(data.color || "#c4a36b");
    const dark = material("#292929");
    const glass = new THREE.MeshStandardMaterial({
        color:"#83a9b1",
        metalness:0.4,
        roughness:0.25
    });
    const wood = material("#79502e");
    const green = material("#497b43");

    const dimensions = data.dimensions || {};

    const width = Math.max(1,Math.min(8,Number(dimensions.width)||3));
    const height = Math.max(1,Math.min(8,Number(dimensions.height)||3));
    const depth = Math.max(1,Math.min(8,Number(dimensions.depth)||3));

    if (category.includes("house")) {
        addBox(model,width,height*0.7,depth,0,height*0.35,0,main);

        const roof = new THREE.Mesh(
            new THREE.ConeGeometry(width*0.78,height*0.5,4),
            material("#936348")
        );

        roof.rotation.y=Math.PI/4;
        roof.position.y=height*0.7+height*0.25;
        roof.castShadow=true;
        model.add(roof);

        addBox(model,width*0.18,height*0.4,0.12,
            0,height*0.2,depth/2+0.07,wood);

        for (const x of [-width*0.28,width*0.28]) {
            addBox(model,width*0.18,height*0.16,0.1,
                x,height*0.43,depth/2+0.08,glass);
        }

        addBox(model,width*0.8,0.12,depth*0.8,
            0,0.06,0,wood);

    } else if (category.includes("car")) {
        addBox(model,width,height*0.28,depth,0,height*0.3,0,main);
        addBox(model,width*0.52,height*0.35,depth*0.78,
            0,height*0.62,0,glass);

        for (const x of [-width*0.32,width*0.32]) {
            for (const z of [-depth*0.48,depth*0.48]) {
                const wheel = new THREE.Mesh(
                    new THREE.CylinderGeometry(
                        height*0.16,height*0.16,0.18,24
                    ),
                    dark
                );

                wheel.rotation.x=Math.PI/2;
                wheel.position.set(x,height*0.17,z);
                model.add(wheel);
            }
        }

        for (const z of [-depth*0.49,depth*0.49]) {
            addBox(model,width*0.14,0.13,0.08,
                0,height*0.35,z,material("#f2d27a"));
        }

    } else if (category.includes("tree")) {
        addCylinder(model,0.16,0.25,height*0.65,
            0,height*0.325,0,wood);

        addSphere(model,width*0.28,
            0,height*0.82,0,green);

        addSphere(model,width*0.19,
            -width*0.17,height*0.72,0,green);

        addSphere(model,width*0.19,
            width*0.17,height*0.72,0,green);

    } else if (category.includes("chair")) {
        addBox(model,width,0.18,depth,0,height*0.55,0,wood);

        addBox(model,width, height*0.5,0.18,
            0,height*0.8,-depth*0.42,wood);

        for (const x of [-width*0.4,width*0.4]) {
            for (const z of [-depth*0.4,depth*0.4]) {
                addBox(model,0.16,height*0.55,0.16,
                    x,height*0.275,z,wood);
            }
        }

    } else if (category.includes("building")) {
        addBox(model,width,height,depth,0,height/2,0,main);

        for (let y=0.3; y<height; y+=0.65) {
            for (let x=-width/2+0.4; x<width/2; x+=0.8) {
                addBox(model,0.35,0.35,0.06,
                    x,y,depth/2+0.04,glass);
            }
        }

    } else if (category.includes("human") ||
               category.includes("person")) {
        addSphere(model,width*0.15,0,height*0.88,0,main);

        addBox(model,width*0.3,height*0.38,depth*0.22,
            0,height*0.57,0,main);

        for (const x of [-width*0.28,width*0.28]) {
            addBox(model,width*0.12,height*0.4,depth*0.12,
                x,height*0.57,0,main);

            addBox(model,width*0.12,height*0.35,depth*0.12,
                x/2,height*0.18,0,wood);
        }

    } else {
        // Generic object for unsupported categories.
        addBox(model,width,height,depth,0,height/2,0,main);
    }

    // Center the generated object.
    model.position.y = 0;
    scene.add(model);

    controls.target.set(0,Math.max(0.5,height/2),0);
    controls.update();

    $("modelStatus").textContent =
        "3D model generated: " + (data.object_name || category);
}

$("rotate").onclick = () => {
    autoRotate = !autoRotate;
    controls.autoRotate = autoRotate;
    $("rotate").textContent =
        "Auto Rotate: " + (autoRotate ? "ON" : "OFF");
};

$("resetCamera").onclick = () => {
    camera3D.position.set(6,5,8);
    controls.target.set(0,1,0);
    controls.update();
};

async function analyzeDrawing() {
    const key = $("apiKey").value.trim();

    if (!key) {
        $("aiStatus").textContent = "Please enter your Gemini API key.";
        return;
    }

    $("aiStatus").textContent = "Sending drawing to Gemini AI...";
    $("analyze").disabled = true;

    try {
        const image = canvas.toDataURL("image/png");

        const response = await fetch("/analyze",{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify({
                image:image,
                api_key:key
            })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.error || "Gemini analysis failed.");
        }

        analysisData = data;

        $("result").textContent = JSON.stringify(data,null,2);
        $("aiStatus").textContent =
            "Recognition complete. Preparing 3D model...";

        // Send structured result to Flask's generation endpoint.
        const generated = await fetch("/generate-3d",{
            method:"POST",
            headers:{"Content-Type":"application/json"},
            body:JSON.stringify(data)
        });

        const modelData = await generated.json();

        if (!generated.ok) {
            throw new Error(modelData.error || "3D generation failed.");
        }

        generateModel(modelData.model_data);

        $("aiStatus").textContent = "AI recognition completed successfully.";

    } catch(error) {
        $("aiStatus").textContent = "Error: " + error.message;
    } finally {
        $("analyze").disabled = false;
    }
}

$("analyze").onclick = analyzeDrawing;

$("exportGLB").onclick = async () => {
    if (!model) {
        $("modelStatus").textContent = "Generate a model first.";
        return;
    }

    try {
        const exporter = new GLTFExporter();

        const result = await exporter.parseAsync(model,{
            binary:true,
            onlyVisible:true
        });

        const blob = new Blob([result],{
            type:"model/gltf-binary"
        });

        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = "gesture-model.glb";
        link.click();

        URL.revokeObjectURL(url);

        $("modelStatus").textContent = "GLB model downloaded.";
    } catch(error) {
        $("modelStatus").textContent =
            "Export error: " + error.message;
    }
};

function resizeViewer() {
    const w = viewer.clientWidth;
    const h = viewer.clientHeight;

    if (!w || !h) return;

    camera3D.aspect = w/h;
    camera3D.updateProjectionMatrix();
    renderer.setSize(w,h);
}

new ResizeObserver(resizeViewer).observe(viewer);

function animate() {
    requestAnimationFrame(animate);
    controls.update();
    renderer.render(scene,camera3D);
}

redraw();
animate();
</script>

</body>
</html>
"""


@app.route("/")
def home():
    return render_template_string(HTML)


@app.route("/health")
def health():
    return jsonify({
        "status": "running",
        "application": "Gesture 3D Studio"
    })


@app.route("/analyze", methods=["POST"])
def analyze():
    try:
        data = request.get_json(silent=True) or {}

        api_key = data.get("api_key", "").strip()
        image_data = data.get("image", "")

        if not api_key:
            return jsonify({"error": "Gemini API key is required."}), 400

        if not isinstance(image_data, str):
            return jsonify({"error": "Invalid image data."}), 400

        match = re.fullmatch(
            r"data:image/png;base64,([A-Za-z0-9+/=]+)",
            image_data
        )

        if not match:
            return jsonify({"error": "Please send a valid PNG drawing."}), 400

        try:
            image_bytes = base64.b64decode(
                match.group(1),
                validate=True
            )

            if len(image_bytes) > 5 * 1024 * 1024:
                return jsonify({"error": "Image exceeds 5 MB."}), 400

            image = Image.open(BytesIO(image_bytes)).convert("RGB")
            image.verify()

            image = Image.open(BytesIO(image_bytes)).convert("RGB")

        except Exception:
            return jsonify({"error": "The drawing image is invalid."}), 400

        client = genai.Client(api_key=api_key)

        prompt = """
You are an object recognition system for a hand-drawn image.

Identify what the drawing represents.

Return only JSON with this exact structure:

{
  "object_name": "House",
  "category": "house",
  "description": "A simple house with a triangular roof",
  "confidence": 0.90,
  "dimensions": {
    "width": 3,
    "height": 3,
    "depth": 3
  },
  "color": "#c4a36b",
  "features": ["walls", "roof", "door", "windows"]
}

Rules:
- Category must be one of house, car, tree, chair,
  building, human, or other.
- Use other for unsupported objects.
- Dimensions are estimated relative proportions,
  not real measurements.
- Use numbers between 1 and 8 for dimensions.
- Confidence must be between 0 and 1.
- Color must be a valid hexadecimal color.
- Describe visible components.
- Do not claim exact reconstruction.
- Return valid JSON only.
"""

        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=[
                prompt,
                image
            ],
            config={
                "response_mime_type": "application/json"
            }
        )

        raw = response.text

        if not raw:
            return jsonify({"error": "Gemini returned an empty response."}), 502

        # Remove Markdown fences if returned by the model.
        raw = re.sub(r"^```(?:json)?\s*", "", raw.strip())
        raw = re.sub(r"\s*```$", "", raw)

        result = json.loads(raw)

        allowed = {
            "house", "car", "tree", "chair",
            "building", "human", "other"
        }

        category = str(result.get("category", "other")).lower()

        if category not in allowed:
            category = "other"

        dimensions = result.get("dimensions", {})

        if not isinstance(dimensions, dict):
            dimensions = {}

        safe_dimensions = {}

        for dimension in ("width", "height", "depth"):
            try:
                value = float(dimensions.get(dimension, 3))
                safe_dimensions[dimension] = max(1, min(8, value))
            except (ValueError, TypeError):
                safe_dimensions[dimension] = 3

        color = str(result.get("color", "#c4a36b"))

        if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
            color = "#c4a36b"

        try:
            confidence = float(result.get("confidence", 0.5))
            confidence = max(0, min(1, confidence))
        except (ValueError, TypeError):
            confidence = 0.5

        features = result.get("features", [])

        if not isinstance(features, list):
            features = []

        clean_result = {
            "object_name": str(result.get("object_name", "Unknown"))[:100],
            "category": category,
            "description": str(result.get("description", ""))[:1000],
            "confidence": confidence,
            "dimensions": safe_dimensions,
            "color": color,
            "features": [str(x)[:100] for x in features[:30]]
        }

        return jsonify(clean_result)

    except json.JSONDecodeError:
        return jsonify({
            "error": "Gemini returned invalid JSON. Please try again."
        }), 502

    except Exception as error:
        message = str(error)
        print("Gemini error:", message)

        if any(x in message.lower() for x in
               ["api_key_invalid", "api key not valid", "invalid api key"]):
            return jsonify({"error": "Invalid Gemini API key."}), 401

        if "429" in message or "resource_exhausted" in message.lower():
            return jsonify({
                "error": "Gemini rate limit or quota exceeded. Try again later."
            }), 429

        return jsonify({
            "error": "Gemini request failed. Check your API key, internet connection and model availability."
        }), 502


@app.route("/generate-3d", methods=["POST"])
def generate_3d():
    global LAST_MODEL

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid model data."}), 400

    allowed = {
        "house", "car", "tree", "chair",
        "building", "human", "other"
    }

    category = str(data.get("category", "other")).lower()

    if category not in allowed:
        category = "other"

    LAST_MODEL = {
        "object_name": str(data.get("object_name", "Unknown"))[:100],
        "category": category,
        "description": str(data.get("description", ""))[:1000],
        "dimensions": data.get("dimensions", {}),
        "color": data.get("color", "#c4a36b"),
        "features": data.get("features", [])
    }

    return jsonify({
        "status": "success",
        "model_data": LAST_MODEL
    })


@app.route("/download", methods=["GET"])
def download():
    # The GLB file is exported by the browser's Three.js GLTFExporter.
    # This endpoint reports the latest generated model.
    if LAST_MODEL is None:
        return jsonify({"error": "No model generated yet."}), 404

    return jsonify({
        "message": "Use the Download GLB button in the browser.",
        "model": LAST_MODEL
    })


@app.errorhandler(413)
def too_large(error):
    return jsonify({"error": "Request is too large."}), 413


if __name__ == "__main__":
    print("=" * 45)
    print("       GESTURE 3D STUDIO")
    print("=" * 45)
    print("Open Chrome: http://127.0.0.1:5000")
    print("Press CTRL+C to stop the server.")
    app.run(host="127.0.0.1", port=5000, debug=False)
