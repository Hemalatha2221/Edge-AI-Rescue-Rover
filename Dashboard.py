from flask import (
    Flask, render_template, jsonify, request,
    send_file, abort
)
from pathlib import Path
from datetime import datetime
from werkzeug.utils import secure_filename
import csv
import io
import math
import threading

import cv2
import pandas as pd
from ultralytics import YOLO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate, Table, TableStyle,
    Paragraph, Spacer
)
from reportlab.lib.styles import getSampleStyleSheet


# --------------------------------------------------
# FLASK CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent

DATA_DIR = BASE_DIR / "data"
CAPTURED_DIR = BASE_DIR / "captured_images"
RESULTS_DIR = BASE_DIR / "detection_results"

DATA_DIR.mkdir(exist_ok=True)
CAPTURED_DIR.mkdir(exist_ok=True)
RESULTS_DIR.mkdir(exist_ok=True)

SENSOR_CSV = DATA_DIR / "sensor_log.csv"
DETECTION_CSV = DATA_DIR / "detection_log.csv"

MODEL_PATH = BASE_DIR / "best.pt"

ALLOWED_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}

# Initial motion threshold.
# This value must be tested and calibrated on the rover.
IMU_MOTION_THRESHOLD_G = 0.10

data_lock = threading.Lock()


# --------------------------------------------------
# YOLO MODEL
# --------------------------------------------------

if not MODEL_PATH.exists():
    raise FileNotFoundError(
        f"YOLO model not found: {MODEL_PATH}\n"
        "Place best.pt in the same folder as app.py."
    )

model = YOLO(str(MODEL_PATH))


# --------------------------------------------------
# LATEST DATA
# --------------------------------------------------

latest_sensor_data = {
    "temperature": None,
    "humidity": None,
    "gas": None,
    "ir_status": "Waiting",
    "roll": None,
    "pitch": None,
    "acceleration_magnitude_g": None,
    "imu_movement": "Waiting",
    "updated_at": None
}

latest_gsm_data = {
    "modem_connected": False,
    "sim_status": "Waiting",
    "network_status": "Waiting",
    "signal_strength": None,
    "sms_status": "Waiting",
    "status": "Waiting",
    "updated_at": None
}

latest_location_data = {
    "x_m": 0.0,
    "y_m": 0.0,
    "orientation_deg": 0.0,
    "status": "Waiting",
    "source": "Relative estimation",
    "gps_available": False,
    "updated_at": None
}

latest_detections = []
latest_image = None


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def timestamp():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower()
        in ALLOWED_EXTENSIONS
    )


def safe_float(value):
    """Convert a value to a finite float, or return None."""

    try:
        result = float(value)

        if math.isfinite(result):
            return result

    except (TypeError, ValueError):
        pass

    return None


def calculate_imu_status(accel_x, accel_y, accel_z):
    """
    Estimate movement from deviation of acceleration magnitude
    from 1 g.

    This is a basic motion indicator, not precise navigation.
    """

    if (
        accel_x is None
        or accel_y is None
        or accel_z is None
    ):
        return None, "IMU DATA UNAVAILABLE"

    magnitude = math.sqrt(
        accel_x ** 2 +
        accel_y ** 2 +
        accel_z ** 2
    )

    dynamic_acceleration = abs(magnitude - 1.0)

    if dynamic_acceleration > IMU_MOTION_THRESHOLD_G:
        movement = "MOVING"
    else:
        movement = "STATIONARY"

    return magnitude, movement


# --------------------------------------------------
# CSV FILE INITIALIZATION
# --------------------------------------------------

def initialize_csv_files():

    sensor_headers = [
        "timestamp",
        "temperature",
        "humidity",
        "gas",
        "ir_status",
        "roll",
        "pitch",
        "imu_movement"
    ]

    detection_headers = [
        "timestamp",
        "class_name",
        "confidence",
        "image"
    ]

    if not SENSOR_CSV.exists():

        with open(
            SENSOR_CSV, "w",
            newline="", encoding="utf-8"
        ) as file:

            writer = csv.writer(file)
            writer.writerow(sensor_headers)

    else:
        # Upgrade an older sensor CSV without losing its records.
        try:
            existing_df = pd.read_csv(SENSOR_CSV)

            for column in sensor_headers:
                if column not in existing_df.columns:
                    existing_df[column] = ""

            existing_df = existing_df[sensor_headers]
            existing_df.to_csv(SENSOR_CSV, index=False)

        except Exception:
            app.logger.exception(
                "Could not upgrade existing sensor CSV."
            )
            raise

    if not DETECTION_CSV.exists():

        with open(
            DETECTION_CSV, "w",
            newline="", encoding="utf-8"
        ) as file:

            writer = csv.writer(file)
            writer.writerow(detection_headers)


initialize_csv_files()


# --------------------------------------------------
# DASHBOARD HOME
# --------------------------------------------------

@app.route("/")
def index():
    return render_template("index.html")


# --------------------------------------------------
# SENSOR DATA API
# --------------------------------------------------

@app.route("/api/sensors", methods=["POST"])
def receive_sensor_data():

    global latest_sensor_data

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid JSON data"
        }), 400

    temperature = safe_float(data.get("temperature_c"))
    humidity = safe_float(data.get("humidity_percent"))
    gas = safe_float(data.get("gas_adc"))

    ir_status = str(data.get("ir_status", "Unknown"))

    mpu = data.get("mpu6050", {})

    if not isinstance(mpu, dict):
        mpu = {}

    accel_x = safe_float(mpu.get("accel_x_g"))
    accel_y = safe_float(mpu.get("accel_y_g"))
    accel_z = safe_float(mpu.get("accel_z_g"))

    roll = None
    pitch = None

    if (
        accel_x is not None
        and accel_y is not None
        and accel_z is not None
    ):

        roll = math.degrees(
            math.atan2(accel_y, accel_z)
        )

        pitch = math.degrees(
            math.atan2(
                -accel_x,
                math.sqrt(accel_y ** 2 + accel_z ** 2)
            )
        )

    acceleration_magnitude, imu_movement = calculate_imu_status(
        accel_x,
        accel_y,
        accel_z
    )

    current_time = timestamp()

    new_data = {
        "temperature": temperature,
        "humidity": humidity,
        "gas": gas,
        "ir_status": ir_status,
        "roll": roll,
        "pitch": pitch,
        "acceleration_magnitude_g": acceleration_magnitude,
        "imu_movement": imu_movement,
        "updated_at": current_time
    }

    with data_lock:

        latest_sensor_data = new_data

        with open(
            SENSOR_CSV, "a",
            newline="", encoding="utf-8"
        ) as file:

            writer = csv.writer(file)

            writer.writerow([
                current_time,
                temperature,
                humidity,
                gas,
                ir_status,
                roll,
                pitch,
                imu_movement
            ])

    return jsonify({
        "success": True,
        "message": "Sensor data received",
        "imu_movement": imu_movement,
        "acceleration_magnitude_g": acceleration_magnitude
    }), 200


# --------------------------------------------------
# GSM COMMUNICATION API
# --------------------------------------------------

@app.route("/api/gsm", methods=["POST"])
def receive_gsm_data():

    global latest_gsm_data

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid JSON data"
        }), 400

    modem_connected = data.get("modem_connected", False)

    if not isinstance(modem_connected, bool):
        return jsonify({
            "success": False,
            "message": "modem_connected must be true or false"
        }), 400

    signal_strength = safe_float(data.get("signal_strength"))

    if signal_strength is not None:
        signal_strength = max(
            0, min(31, signal_strength)
        )

    new_data = {
        "modem_connected": modem_connected,
        "sim_status": str(data.get("sim_status", "Unknown")),
        "network_status": str(data.get("network_status", "Unknown")),
        "signal_strength": signal_strength,
        "sms_status": str(data.get("sms_status", "Unknown")),
        "status": str(data.get("status", "Unknown")),
        "updated_at": timestamp()
    }

    with data_lock:
        latest_gsm_data = new_data

    return jsonify({
        "success": True,
        "message": "GSM data received"
    }), 200


# --------------------------------------------------
# LOCATION API
# Accepts both old and new Pi JSON field names.
# These are relative estimates, NOT GPS coordinates.
# --------------------------------------------------

@app.route("/api/location", methods=["POST"])
def receive_location_data():

    global latest_location_data

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "Invalid JSON data"
        }), 400

    x = safe_float(data.get("x_m", data.get("x")))
    y = safe_float(data.get("y_m", data.get("y")))

    orientation = safe_float(
        data.get(
            "orientation_deg",
            data.get("heading_degrees")
        )
    )

    if x is None or y is None or orientation is None:
        return jsonify({
            "success": False,
            "message": "Missing or invalid location values",
            "received_data": data
        }), 400

    location_status = data.get(
        "status",
        data.get("movement", "Available")
    )

    location_source = data.get(
        "source",
        data.get("position_type", "Relative estimation")
    )

    gps_available = data.get("gps_available", False)

    new_data = {
        "x_m": x,
        "y_m": y,
        "orientation_deg": orientation % 360,
        "status": str(location_status),
        "source": str(location_source),
        "gps_available": gps_available is True,
        "updated_at": timestamp()
    }

    with data_lock:
        latest_location_data = new_data

    return jsonify({
        "success": True,
        "message": "Location data received",
        "location": new_data
    }), 200


# --------------------------------------------------
# LATEST SENSOR DATA
# --------------------------------------------------

@app.route("/api/latest", methods=["GET"])
def latest_sensor():

    with data_lock:
        return jsonify(latest_sensor_data)


# --------------------------------------------------
# MAIN DASHBOARD DATA API
# --------------------------------------------------

@app.route("/api/data", methods=["GET"])
def get_dashboard_data():

    with data_lock:

        sensor_data = dict(latest_sensor_data)
        gsm_data = dict(latest_gsm_data)
        location_data = dict(latest_location_data)

        detections = list(latest_detections)
        image_data = latest_image

    sensor_logs = []

    if SENSOR_CSV.exists():

        try:
            df = pd.read_csv(SENSOR_CSV)

            sensor_logs = df.tail(100).fillna("").to_dict(
                orient="records"
            )

        except Exception:
            sensor_logs = []

    detection_logs = []

    if DETECTION_CSV.exists():

        try:
            df = pd.read_csv(DETECTION_CSV)

            detection_logs = df.tail(100).fillna("").to_dict(
                orient="records"
            )

        except Exception:
            detection_logs = []

    images = []

    for folder in [CAPTURED_DIR, RESULTS_DIR]:

        for image_path in folder.iterdir():

            if (
                image_path.is_file()
                and image_path.suffix.lower() in {
                    ".jpg", ".jpeg", ".png", ".webp"
                }
            ):

                images.append({
                    "filename": image_path.name,
                    "url": (
                        f"/images/"
                        f"{image_path.parent.name}/"
                        f"{image_path.name}"
                    ),
                    "modified": image_path.stat().st_mtime
                })

    images.sort(
        key=lambda item: item["modified"],
        reverse=True
    )

    return jsonify({
        "sensors": sensor_data,
        "gsm": gsm_data,
        "location": location_data,
        "detections": detections,
        "latest_image": image_data,
        "sensor_logs": sensor_logs,
        "detection_logs": detection_logs,
        "images": images[:20]
    })


# --------------------------------------------------
# IMAGE UPLOAD AND YOLO INFERENCE
# --------------------------------------------------

@app.route("/api/upload_image", methods=["POST"])
def upload_image():

    global latest_detections, latest_image

    if "image" not in request.files:
        return jsonify({
            "success": False,
            "message": "No image uploaded"
        }), 400

    uploaded_file = request.files["image"]

    if not uploaded_file.filename:
        return jsonify({
            "success": False,
            "message": "No filename provided"
        }), 400

    if not allowed_file(uploaded_file.filename):
        return jsonify({
            "success": False,
            "message": "Unsupported image format"
        }), 400

    safe_name = secure_filename(uploaded_file.filename)
    extension = safe_name.rsplit(".", 1)[1].lower()

    current_time = datetime.now().strftime(
        "%Y%m%d_%H%M%S_%f"
    )

    original_filename = (
        f"capture_{current_time}.{extension}"
    )

    original_path = CAPTURED_DIR / original_filename

    uploaded_file.save(original_path)

    image = cv2.imread(str(original_path))

    if image is None:

        original_path.unlink(missing_ok=True)

        return jsonify({
            "success": False,
            "message": "Unable to read uploaded image"
        }), 400

    try:

        results = model.predict(
            source=image,
            conf=0.25,
            verbose=False
        )

        result = results[0]

        annotated_image = result.plot()

        annotated_filename = (
            f"detection_{current_time}.jpg"
        )

        annotated_path = RESULTS_DIR / annotated_filename

        if not cv2.imwrite(
            str(annotated_path),
            annotated_image
        ):
            raise RuntimeError(
                "Could not save annotated image"
            )

        detections = []

        names = result.names

        for box in result.boxes:

            class_id = int(box.cls[0].item())
            confidence = float(box.conf[0].item())

            class_name = names.get(
                class_id,
                str(class_id)
            )

            detections.append({
                "class_id": class_id,
                "class_name": class_name,
                "confidence": round(confidence, 4)
            })

        current_time_text = timestamp()

        with data_lock:

            latest_detections = detections

            latest_image = {
                "original": original_filename,
                "annotated": annotated_filename,
                "uploaded_at": current_time_text
            }

            with open(
                DETECTION_CSV,
                "a",
                newline="",
                encoding="utf-8"
            ) as csv_file:

                writer = csv.writer(csv_file)

                for detection in detections:

                    writer.writerow([
                        current_time_text,
                        detection["class_name"],
                        detection["confidence"],
                        annotated_filename
                    ])

        return jsonify({
            "success": True,
            "message": "Image uploaded and analyzed successfully",
            "original_image": original_filename,
            "annotated_image": annotated_filename,
            "detections": detections
        }), 200

    except Exception as error:

        app.logger.exception("YOLO inference failed")

        return jsonify({
            "success": False,
            "message": "Image saved, but inference failed",
            "error": str(error)
        }), 500


# --------------------------------------------------
# SERVE CAPTURED AND ANNOTATED IMAGES
# --------------------------------------------------

@app.route("/images/<folder>/<path:filename>")
def serve_image(folder, filename):

    if folder == "captured_images":
        directory = CAPTURED_DIR

    elif folder == "detection_results":
        directory = RESULTS_DIR

    else:
        abort(404)

    image_path = (directory / filename).resolve()

    if not image_path.is_relative_to(directory.resolve()):
        abort(404)

    if not image_path.is_file():
        abort(404)

    return send_file(image_path)


# --------------------------------------------------
# SENSOR CSV DOWNLOAD
# --------------------------------------------------

@app.route("/download/sensors")
def download_sensor_csv():

    if not SENSOR_CSV.exists():
        abort(404)

    return send_file(
        SENSOR_CSV,
        as_attachment=True,
        download_name="rover_sensor_log.csv"
    )


# --------------------------------------------------
# DETECTION CSV DOWNLOAD
# --------------------------------------------------

@app.route("/download/detections")
def download_detection_csv():

    if not DETECTION_CSV.exists():
        abort(404)

    return send_file(
        DETECTION_CSV,
        as_attachment=True,
        download_name="rover_detection_log.csv"
    )


# --------------------------------------------------
# PDF REPORT
# --------------------------------------------------

@app.route("/download/report")
def download_report():

    buffer = io.BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4
    )

    styles = getSampleStyleSheet()

    elements = []

    elements.append(
        Paragraph(
            "EDGE-AI POWERED AUTONOMOUS RESCUE ROVER",
            styles["Title"]
        )
    )

    elements.append(
        Paragraph(
            "Disaster Management - System Report",
            styles["Heading2"]
        )
    )

    elements.append(Spacer(1, 15))

    elements.append(
        Paragraph(
            f"Generated: {timestamp()}",
            styles["Normal"]
        )
    )

    elements.append(Spacer(1, 15))

    with data_lock:

        sensor_snapshot = dict(latest_sensor_data)
        gsm_snapshot = dict(latest_gsm_data)
        location_snapshot = dict(latest_location_data)
        detection_snapshot = list(latest_detections)

    # SENSOR TABLE

    elements.append(
        Paragraph(
            "Latest Sensor Readings",
            styles["Heading2"]
        )
    )

    sensor_table_data = [
        ["Parameter", "Latest Value"],
        ["Temperature", str(sensor_snapshot["temperature"])],
        ["Humidity", str(sensor_snapshot["humidity"])],
        ["Gas ADC", str(sensor_snapshot["gas"])],
        ["IR Status", str(sensor_snapshot["ir_status"])],
        ["Roll", str(sensor_snapshot["roll"])],
        ["Pitch", str(sensor_snapshot["pitch"])],
        [
            "Acceleration Magnitude (g)",
            str(sensor_snapshot["acceleration_magnitude_g"])
        ],
        ["IMU Movement", str(sensor_snapshot["imu_movement"])]
    ]

    sensor_table = Table(sensor_table_data)

    sensor_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26364A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))

    elements.append(sensor_table)
    elements.append(Spacer(1, 15))

    # GSM TABLE

    elements.append(
        Paragraph(
            "GSM Communication Status",
            styles["Heading2"]
        )
    )

    gsm_table_data = [
        ["Parameter", "Value"],
        ["Modem Connected", str(gsm_snapshot["modem_connected"])],
        ["SIM Status", gsm_snapshot["sim_status"]],
        ["Network Status", gsm_snapshot["network_status"]],
        ["Signal Strength", str(gsm_snapshot["signal_strength"])],
        ["SMS Status", gsm_snapshot["sms_status"]]
    ]

    gsm_table = Table(gsm_table_data)

    gsm_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26364A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))

    elements.append(gsm_table)
    elements.append(Spacer(1, 15))

    # LOCATION TABLE

    elements.append(
        Paragraph(
            "Relative Location Estimate",
            styles["Heading2"]
        )
    )

    location_table_data = [
        ["Parameter", "Value"],
        ["X Position (m)", str(location_snapshot["x_m"])],
        ["Y Position (m)", str(location_snapshot["y_m"])],
        [
            "Orientation (degrees)",
            str(location_snapshot["orientation_deg"])
        ],
        ["Status", location_snapshot["status"]],
        ["Source", location_snapshot["source"]],
        ["GPS Available", str(location_snapshot["gps_available"])]
    ]

    location_table = Table(location_table_data)

    location_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26364A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))

    elements.append(location_table)
    elements.append(Spacer(1, 15))

    # YOLO DETECTION TABLE

    elements.append(
        Paragraph(
            "Latest YOLO Detections",
            styles["Heading2"]
        )
    )

    detection_table_data = [
        ["Class", "Confidence"]
    ]

    for detection in detection_snapshot:

        detection_table_data.append([
            detection["class_name"],
            f'{detection["confidence"]:.2%}'
        ])

    if len(detection_table_data) == 1:
        detection_table_data.append([
            "No detections yet",
            "-"
        ])

    detection_table = Table(detection_table_data)

    detection_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#26364A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("PADDING", (0, 0), (-1, -1), 7)
    ]))

    elements.append(detection_table)

    # BUILD AND SEND PDF

    document.build(elements)

    buffer.seek(0)

    return send_file(
        buffer,
        mimetype="application/pdf",
        as_attachment=True,
        download_name="rescue_rover_report.pdf"
    )


# --------------------------------------------------
# RUN FLASK SERVER
# --------------------------------------------------

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
