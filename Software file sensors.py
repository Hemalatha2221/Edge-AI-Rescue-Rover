#!/usr/bin/env python3

import os
import time
import math
import threading
import requests
import cv2
import serial
import board
import adafruit_dht
import smbus2
import spidev
import RPi.GPIO as GPIO

import motor_control

from datetime import datetime


# =========================================================
# 1. DASHBOARD CONFIGURATION
# =========================================================

LAPTOP_URL = "http://10.171.246.7:5000"

SENSOR_URL = LAPTOP_URL + "/api/sensors"
LOCATION_URL = LAPTOP_URL + "/api/location"
GSM_URL = LAPTOP_URL + "/api/gsm"
IMAGE_UPLOAD_URL = LAPTOP_URL + "/api/upload_image"
HEALTH_URL = LAPTOP_URL + "/api/health"

REQUEST_TIMEOUT = 5
IMAGE_UPLOAD_TIMEOUT = 120

SENSOR_INTERVAL = 2
GSM_INTERVAL = 30

OUTPUT_FOLDER = os.path.expanduser(
    "~/Pictures/captured_images"
)

os.makedirs(OUTPUT_FOLDER, exist_ok=True)


# =========================================================
# 2. HARDWARE CONFIGURATION
# =========================================================

DHT_PIN = board.D17

IR_PIN = 27
OBSTACLE_ACTIVE_LOW = True

IN1 = 5
IN2 = 6
IN3 = 13
IN4 = 19

# Keep False until wiring and power are verified.
ENABLE_MOTOR_CONTROL = False

MOTOR_FORWARD_DURATION = 5.0
MOTOR_REVERSE_DURATION = 1.0
OBSTACLE_CHECK_INTERVAL = 0.05

IMU_ADDRESS = 0x68
WHO_AM_I_REGISTER = 0x75
POWER_REGISTER = 0x6B
DATA_REGISTER = 0x3B

ACCEL_SCALE = 16384.0
GYRO_SCALE = 131.0

SPI_BUS = 0
SPI_DEVICE = 0
GAS_CHANNEL = 0

GSM_PORT = "/dev/serial0"
GSM_BAUDRATE = 9600

CAMERA_WIDTH = 640
CAMERA_HEIGHT = 480


# =========================================================
# 3. GLOBAL VARIABLES
# =========================================================

dht = None
i2c_bus = None
spi = None
gsm = None
camera = None

imu_available = False
gpio_initialized = False

stop_event = threading.Event()

data_lock = threading.Lock()
motor_lock = threading.Lock()
camera_lock = threading.Lock()
gsm_lock = threading.Lock()
imu_lock = threading.Lock()

rover_x = 0.0
rover_y = 0.0
rover_heading = 0.0

gyro_z_offset = 0.0
previous_location_time = None

location_status = "INITIALIZING"
motor_status = "STOPPED"

latest_sensor_data = {}
latest_location_data = {}
latest_gsm_data = {}


# =========================================================
# 4. DASHBOARD COMMUNICATION
# =========================================================

def send_data(url, data, label):

    try:

        response = requests.post(
            url,
            json=data,
            timeout=REQUEST_TIMEOUT
        )

        if response.status_code == 200:

            print(f"[DASHBOARD] {label} uploaded successfully")

        else:

            print(
                f"[DASHBOARD ERROR] {label}: "
                f"HTTP {response.status_code}"
            )

    except requests.RequestException as error:

        print(f"[DASHBOARD ERROR] {label}: {error}")


def check_dashboard():

    try:

        response = requests.get(
            HEALTH_URL,
            timeout=REQUEST_TIMEOUT
        )

        print(
            "[DASHBOARD] Health check:",
            response.status_code,
            response.text[:200]
        )

    except requests.RequestException as error:

        print("[DASHBOARD] Server unavailable:", error)


# =========================================================
# 5. GPIO INITIALIZATION
# =========================================================

def initialize_gpio():

    global gpio_initialized

    GPIO.setwarnings(False)
    GPIO.setmode(GPIO.BCM)

    GPIO.setup(IR_PIN, GPIO.IN)

    # Initialize motor pins using the separate motor module.
    motor_control.initialize()

    gpio_initialized = True

    print("[OK] GPIO initialized")


# =========================================================
# 6. MOTOR CONTROL
# =========================================================

def stop():

    global motor_status

    if not gpio_initialized:
        return

    with motor_lock:

        motor_control.stop()
        motor_status = "STOPPED"


def forward():

    global motor_status

    if not ENABLE_MOTOR_CONTROL:
        return

    with motor_lock:

        motor_control.forward()
        motor_status = "FORWARD"


def backward():

    global motor_status

    if not ENABLE_MOTOR_CONTROL:
        return

    with motor_lock:

        motor_control.backward()
        motor_status = "BACKWARD"


def turn_left():

    global motor_status

    if not ENABLE_MOTOR_CONTROL:
        return

    with motor_lock:

        motor_control.turn_left()
        motor_status = "TURNING LEFT"


def turn_right():

    global motor_status

    if not ENABLE_MOTOR_CONTROL:
        return

    with motor_lock:

        motor_control.turn_right()
        motor_status = "TURNING RIGHT"


# =========================================================
# 7. IR SENSOR
# =========================================================

def read_ir_sensor():

    try:

        value = GPIO.input(IR_PIN)

        if OBSTACLE_ACTIVE_LOW:

            if value == GPIO.LOW:
                return "OBSTACLE DETECTED"

        else:

            if value == GPIO.HIGH:
                return "OBSTACLE DETECTED"

        return "NO OBSTACLE"

    except Exception as error:

        print("[IR ERROR]", error)

        return "UNAVAILABLE"


def obstacle_detected():

    return read_ir_sensor() == "OBSTACLE DETECTED"


# =========================================================
# 8. AUTONOMOUS MOTOR CONTROL
# =========================================================

def autonomous_motor_control():

    print("[MOTOR] Autonomous movement started")

    while not stop_event.is_set():

        # Check obstacle before starting forward.
        if obstacle_detected():

            print("[SAFETY] Obstacle detected!")

            stop()

            if stop_event.wait(0.2):
                break

            backward()

            if stop_event.wait(MOTOR_REVERSE_DURATION):
                break

            stop()

            if stop_event.wait(1):
                break

            continue

        # Move forward for 5 seconds.
        forward()

        print("[MOTOR] Moving forward for 5 seconds")

        start_time = time.monotonic()
        obstacle_hit = False

        while (
            time.monotonic() - start_time
            < MOTOR_FORWARD_DURATION
            and not stop_event.is_set()
        ):

            if obstacle_detected():

                obstacle_hit = True

                print("[SAFETY] Obstacle detected during movement")

                stop()

                break

            stop_event.wait(OBSTACLE_CHECK_INTERVAL)

        if stop_event.is_set():
            break

        # Obstacle avoidance.
        if obstacle_hit:

            if stop_event.wait(0.2):
                break

            backward()

            if stop_event.wait(MOTOR_REVERSE_DURATION):
                break

            stop()

            if stop_event.wait(1):
                break

            continue

        # Normal movement completed.
        stop()

        print("[CAMERA] Rover stopped for image capture")

        if stop_event.wait(0.5):
            break

        capture_image()

        print("[CAMERA] Capture cycle completed")

        if stop_event.wait(0.5):
            break

    stop()

    print("[MOTOR] Autonomous movement stopped")


# =========================================================
# 9. DHT11 INITIALIZATION
# =========================================================

def initialize_dht():

    global dht

    try:

        dht = adafruit_dht.DHT11(DHT_PIN)

        print("[OK] DHT11 initialized")

    except Exception as error:

        print("[DHT11 ERROR]", error)

        dht = None


def read_dht11():

    if dht is None:
        return None, None

    try:

        temperature = dht.temperature
        humidity = dht.humidity

        if temperature is None or humidity is None:
            return None, None

        return temperature, humidity

    except RuntimeError:

        return None, None

    except Exception as error:

        print("[DHT11 ERROR]", error)

        return None, None


# =========================================================
# 10. IMU INITIALIZATION
# =========================================================

def initialize_imu():

    global i2c_bus
    global imu_available

    imu_available = False

    try:

        i2c_bus = smbus2.SMBus(1)

        device_id = i2c_bus.read_byte_data(
            IMU_ADDRESS,
            WHO_AM_I_REGISTER
        )

        print("[IMU] WHO_AM_I:", hex(device_id))

        i2c_bus.write_byte_data(
            IMU_ADDRESS,
            POWER_REGISTER,
            0x00
        )

        time.sleep(0.2)

        i2c_bus.write_byte_data(
            IMU_ADDRESS,
            0x1C,
            0x00
        )

        i2c_bus.write_byte_data(
            IMU_ADDRESS,
            0x1B,
            0x00
        )

        test_data = i2c_bus.read_i2c_block_data(
            IMU_ADDRESS,
            DATA_REGISTER,
            14
        )

        if len(test_data) != 14:
            raise RuntimeError("IMU communication failed")

        imu_available = True

        print("[OK] IMU initialized")

        return True

    except Exception as error:

        print("[IMU INITIALIZATION ERROR]", error)

        imu_available = False

        if i2c_bus is not None:

            try:
                i2c_bus.close()
            except Exception:
                pass

        i2c_bus = None

        return False


# =========================================================
# 11. MCP3008 INITIALIZATION
# =========================================================

def initialize_mcp3008():

    global spi

    try:

        spi = spidev.SpiDev()

        spi.open(SPI_BUS, SPI_DEVICE)

        spi.max_speed_hz = 1350000
        spi.mode = 0

        print("[OK] MCP3008 initialized")

    except Exception as error:

        print("[MCP3008 ERROR]", error)

        spi = None


# =========================================================
# 12. GSM INITIALIZATION
# =========================================================

def gsm_command(command, wait_time=1):

    if gsm is None:
        return "GSM UNAVAILABLE"

    try:

        with gsm_lock:

            gsm.reset_input_buffer()

            gsm.write(
                (command + "\r\n").encode("ascii")
            )

            gsm.flush()

            time.sleep(wait_time)

            response = gsm.read_all().decode(
                "utf-8",
                errors="replace"
            ).strip()

        return response if response else "NO RESPONSE"

    except Exception as error:

        return f"GSM ERROR: {error}"


def initialize_gsm():

    global gsm

    try:

        gsm = serial.Serial(
            port=GSM_PORT,
            baudrate=GSM_BAUDRATE,
            timeout=2,
            write_timeout=2
        )

        time.sleep(2)

        response = gsm_command("AT")

        if "OK" in response:
            print("[OK] SIM800L connected")
        else:
            print("[GSM WARNING]", response)

    except Exception as error:

        print("[GSM ERROR]", error)

        gsm = None


# =========================================================
# 13. MCP3008 GAS SENSOR
# =========================================================

def read_adc(channel):

    if spi is None:
        return None

    try:

        response = spi.xfer2([
            1,
            (8 + channel) << 4,
            0
        ])

        value = (
            ((response[1] & 3) << 8)
            + response[2]
        )

        return value

    except Exception as error:

        print("[ADC ERROR]", error)

        return None


def read_gas_sensor():

    return read_adc(GAS_CHANNEL)


# =========================================================
# 14. IMU DATA READING
# =========================================================

def read_signed_word(high_byte, low_byte):

    value = (high_byte << 8) | low_byte

    if value >= 32768:
        value -= 65536

    return value


def read_imu():

    if not imu_available or i2c_bus is None:
        return None

    try:

        with imu_lock:

            data = i2c_bus.read_i2c_block_data(
                IMU_ADDRESS,
                DATA_REGISTER,
                14
            )

        ax_raw = read_signed_word(data[0], data[1])
        ay_raw = read_signed_word(data[2], data[3])
        az_raw = read_signed_word(data[4], data[5])

        temp_raw = read_signed_word(data[6], data[7])

        gx_raw = read_signed_word(data[8], data[9])
        gy_raw = read_signed_word(data[10], data[11])
        gz_raw = read_signed_word(data[12], data[13])

        ax = ax_raw / ACCEL_SCALE
        ay = ay_raw / ACCEL_SCALE
        az = az_raw / ACCEL_SCALE

        gx = gx_raw / GYRO_SCALE
        gy = gy_raw / GYRO_SCALE
        gz = gz_raw / GYRO_SCALE

        imu_temperature = (
            temp_raw / 340.0
        ) + 36.53

        magnitude = math.sqrt(
            ax**2 + ay**2 + az**2
        )

        roll = math.degrees(
            math.atan2(ay, az)
        )

        pitch = math.degrees(
            math.atan2(
                -ax,
                math.sqrt(ay**2 + az**2)
            )
        )

        return {

            "accel_x_g": round(ax, 3),
            "accel_y_g": round(ay, 3),
            "accel_z_g": round(az, 3),

            "gyro_x_dps": round(gx, 2),
            "gyro_y_dps": round(gy, 2),
            "gyro_z_dps": round(gz, 2),

            "imu_temperature_c": round(
                imu_temperature, 2
            ),

            "acceleration_magnitude_g": round(
                magnitude, 3
            ),

            "roll": round(roll, 2),
            "pitch": round(pitch, 2)

        }

    except Exception as error:

        print("[IMU READING ERROR]", error)

        return None


# =========================================================
# 15. GYROSCOPE CALIBRATION
# =========================================================

def calibrate_gyroscope(samples=100):

    global gyro_z_offset

    if not imu_available:
        return

    readings = []

    print("[IMU] Keep the rover stationary")
    print("[IMU] Calibration started")

    for _ in range(samples):

        imu = read_imu()

        if imu is not None:

            readings.append(
                imu["gyro_z_dps"]
            )

        time.sleep(0.02)

    if readings:

        gyro_z_offset = sum(readings) / len(readings)

        print(
            "[IMU] Gyro Z offset:",
            round(gyro_z_offset, 3)
        )

    else:

        print("[IMU] Calibration failed")


# =========================================================
# 16. RELATIVE LOCATION ESTIMATION
# =========================================================

def estimate_location(imu_data):

    global rover_heading
    global previous_location_time
    global location_status

    current_time = time.monotonic()

    if imu_data is None:

        location_status = "IMU UNAVAILABLE"

    else:

        if previous_location_time is None:

            previous_location_time = current_time

            location_status = (
                "RELATIVE HEADING AVAILABLE"
            )

        else:

            dt = (
                current_time -
                previous_location_time
            )

            previous_location_time = current_time

            corrected_gyro = (
                imu_data["gyro_z_dps"] -
                gyro_z_offset
            )

            rover_heading += corrected_gyro * dt

            rover_heading = (
                rover_heading + 180
            ) % 360 - 180

            location_status = (
                "RELATIVE HEADING AVAILABLE"
            )

    return {

        "x_m": rover_x,
        "y_m": rover_y,

        "orientation_deg": round(
            rover_heading, 2
        ),

        "status": location_status,

        "source": "Relative IMU heading estimate",

        "gps_available": False,

        "updated_at": datetime.now().isoformat()

    }


# =========================================================
# 17. GSM STATUS
# =========================================================

def check_gsm_status():

    if gsm is None:

        return {

            "modem_connected": False,
            "sim_status": "Unavailable",
            "network_status": "Unavailable",
            "signal_strength": None,
            "sms_status": "Not configured",
            "status": "GSM unavailable",
            "updated_at": datetime.now().isoformat()

        }

    ati = gsm_command("ATI")
    cpin = gsm_command("AT+CPIN?")
    csq = gsm_command("AT+CSQ")
    creg = gsm_command("AT+CREG?")

    signal = None

    try:

        if "+CSQ:" in csq:

            signal = int(
                csq.split("+CSQ:")[1]
                .split(",")[0]
                .strip()
            )

            if signal == 99:
                signal = None

    except Exception:
        pass

    return {

        "modem_connected": "OK" in ati,

        "sim_status": (
            "Ready" if "READY" in cpin
            else "Check SIM"
        ),

        "network_status": (
            "Registered"
            if ",1" in creg or ",5" in creg
            else "Not registered"
        ),

        "signal_strength": signal,

        "sms_status": "Not configured",

        "status": (
            "Connected" if "OK" in ati
            else "No response"
        ),

        "updated_at": datetime.now().isoformat()

    }


# =========================================================
# 18. USB CAMERA INITIALIZATION
# =========================================================

def initialize_camera():

    global camera

    print("[CAMERA] Searching for USB camera")

    for index in range(4):

        test_camera = cv2.VideoCapture(
            index,
            cv2.CAP_V4L2
        )

        if test_camera.isOpened():

            test_camera.set(
                cv2.CAP_PROP_FRAME_WIDTH,
                CAMERA_WIDTH
            )

            test_camera.set(
                cv2.CAP_PROP_FRAME_HEIGHT,
                CAMERA_HEIGHT
            )

            success, frame = test_camera.read()

            if success and frame is not None:

                camera = test_camera

                print(
                    "[OK] USB camera detected at index",
                    index
                )

                return True

        test_camera.release()

    print("[CAMERA] USB camera unavailable")

    return False


# =========================================================
# 19. CAMERA CAPTURE AND DASHBOARD UPLOAD
# =========================================================

def capture_image():

    if camera is None or not camera.isOpened():

        print("[CAMERA] Camera unavailable")

        return

    try:

        # Discard a few buffered frames while stationary
        # so that the captured image is fresh.
        with camera_lock:

            for _ in range(3):
                camera.grab()

            success, frame = camera.read()

        if not success or frame is None:

            print("[CAMERA] Capture failed")

            return

        timestamp = datetime.now()

        filename = (
            "rover_" +
            timestamp.strftime("%Y%m%d_%H%M%S_%f") +
            ".jpg"
        )

        filepath = os.path.join(
            OUTPUT_FOLDER,
            filename
        )

        saved = cv2.imwrite(filepath, frame)

        if not saved:

            print("[CAMERA] Local image save failed")

            return

        print("[CAMERA] Image saved:", filepath)

        encode_success, encoded_image = cv2.imencode(
            ".jpg",
            frame,
            [int(cv2.IMWRITE_JPEG_QUALITY), 85]
        )

        if not encode_success:

            print("[CAMERA] Image encoding failed")

            return

        image_bytes = encoded_image.tobyte
        print("[CAMERA] Uploading image to laptop...")

        response = requests.post(

            IMAGE_UPLOAD_URL,

            files={
                "image": (
                    filename,
                    image_bytes,
                    "image/jpeg"
                )
            },

            data={
                "source": "Raspberry Pi USB Camera",
                "timestamp": timestamp.isoformat()
            },

            timeout=IMAGE_UPLOAD_TIMEOUT

        )

        if response.status_code == 200:

            print("[CAMERA] Image uploaded successfully")

            try:

                result = response.json()

                print("[CAMERA] Server response:", result)

                detections = result.get("detections", [])

                if detections:

                    print("[YOLO] Detections:")

                    for detection in detections:

                        print(
                            detection.get(
                                "class_name",
                                "Unknown"
                            ),
                            "Confidence:",
                            detection.get(
                                "confidence",
                                "Unknown"
                            )
                        )

                else:

                    print("[YOLO] No objects detected")

            except ValueError:

                print("[CAMERA] Response was not JSON")

        else:

            print(
                "[CAMERA ERROR] Upload failed:",
                response.status_code
            )

            print(response.text[:500])

    except requests.RequestException as error:

        print("[CAMERA] Upload connection failed:", error)

    except Exception as error:

        print("[CAMERA ERROR]", error)
# =========================================================
# 20. SENSOR DISPLAY
# =========================================================

def display_sensor_values(
    temperature,
    humidity,
    ir_status,
    gas,
    imu,
    location
):

    print("\n")
    print("=" * 55)
    print("          EDGE-AI RESCUE ROVER")
    print("=" * 55)

    print("\n[DHT11 SENSOR]")
    print("Temperature:", temperature, "°C")
    print("Humidity:", humidity, "%")

    print("\n[IR SENSOR]")
    print("Obstacle status:", ir_status)

    print("\n[GAS SENSOR]")
    print("ADC Value:", gas)

    print("\n[IMU SENSOR]")

    if imu is not None:

        print("Accelerometer X:", imu["accel_x_g"], "g")
        print("Accelerometer Y:", imu["accel_y_g"], "g")
        print("Accelerometer Z:", imu["accel_z_g"], "g")

        print("Gyroscope X:", imu["gyro_x_dps"], "°/s")
        print("Gyroscope Y:", imu["gyro_y_dps"], "°/s")
        print("Gyroscope Z:", imu["gyro_z_dps"], "°/s")

        print("Roll:", imu["roll"], "degrees")
        print("Pitch:", imu["pitch"], "degrees")

        print(
            "IMU Temperature:",
            imu["imu_temperature_c"],
            "°C"
        )

    else:

        print("IMU unavailable")

    print("\n[RELATIVE HEADING]")

    print(
        "Heading:",
        location["orientation_deg"],
        "degrees"
    )

    print("Status:", location["status"])

    print("\n[MOTOR STATUS]")
    print("Motor:", motor_status)

    print("=" * 55)


# =========================================================
# 21. SENSOR WORKER
# =========================================================

def sensor_worker():

    global latest_sensor_data
    global latest_location_data

    while not stop_event.is_set():

        try:

            temperature, humidity = read_dht11()

            ir_status = read_ir_sensor()

            gas = read_gas_sensor()

            imu = read_imu()

            location = estimate_location(imu)

            sensor_data = {

                "temperature": temperature,
                "humidity": humidity,
                "gas": gas,

                "roll": (
                    imu["roll"] if imu else None
                ),

                "pitch": (
                    imu["pitch"] if imu else None
                ),

                "imu_movement": (
                    "Available" if imu else "Unavailable"
                ),

                "temperature_c": temperature,
                "humidity_percent": humidity,
                "gas_adc": gas,

                "ir_status": ir_status,

                "imu_status": (
                    "AVAILABLE" if imu else "UNAVAILABLE"
                ),

                "mpu6050": imu,

                "updated_at": datetime.now().isoformat()

            }

            with data_lock:

                latest_sensor_data = sensor_data
                latest_location_data = location

            display_sensor_values(
                temperature,
                humidity,
                ir_status,
                gas,
                imu,
                location
            )

            send_data(
                SENSOR_URL,
                sensor_data,
                "Sensor readings"
            )

            send_data(
                LOCATION_URL,
                location,
                "Location information"
            )

        except Exception as error:

            print("[SENSOR WORKER ERROR]", error)

        stop_event.wait(SENSOR_INTERVAL)


# =========================================================
# 22. GSM WORKER
# =========================================================

def gsm_worker():

    global latest_gsm_data

    while not stop_event.is_set():

        try:

            gsm_data = check_gsm_status()

            with data_lock:
                latest_gsm_data = gsm_data

            print("\n[GSM STATUS]")

            print("Modem:", gsm_data["status"])
            print("SIM:", gsm_data["sim_status"])
            print("Network:", gsm_data["network_status"])
            print("Signal:", gsm_data["signal_strength"])

            send_data(
                GSM_URL,
                gsm_data,
                "GSM information"
            )

        except Exception as error:

            print("[GSM WORKER ERROR]", error)

        stop_event.wait(GSM_INTERVAL)


# =========================================================
# 23. MAIN PROGRAM
# =========================================================

def main():

    sensor_thread = None
    gsm_thread = None
    motor_thread = None

    try:

        print("\nINITIALIZING EDGE-AI RESCUE ROVER")
        print("=" * 55)

        check_dashboard()

        # Initialize hardware.
        initialize_gpio()
        initialize_dht()
        initialize_imu()
        initialize_mcp3008()
        initialize_gsm()

        camera_available = initialize_camera()

        stop()

        # Calibrate IMU.
        if imu_available:
            calibrate_gyroscope()

        # Start sensor monitoring.
        sensor_thread = threading.Thread(
            target=sensor_worker,
            daemon=True
        )

        sensor_thread.start()

        # Start GSM monitoring.
        gsm_thread = threading.Thread(
            target=gsm_worker,
            daemon=True
        )

        gsm_thread.start()

        print("[SYSTEM] Sensor monitoring started")
        print("[SYSTEM] GSM monitoring started")

        if camera_available:
            print("[SYSTEM] Camera ready")
        else:
            print("[SYSTEM] Camera unavailable")

        # Start autonomous motor thread.
        if ENABLE_MOTOR_CONTROL:

            motor_thread = threading.Thread(
                target=autonomous_motor_control,
                daemon=True
            )

            motor_thread.start()

            print("[SYSTEM] Autonomous motor control started")

        else:

            print("[SYSTEM] Motor control disabled for safety")

        # Keep the main program running.
        while not stop_event.wait(1):
            pass

    except KeyboardInterrupt:

        print("\n[SYSTEM] Interrupted")

    except Exception as error:

        print("[SYSTEM ERROR]", error)

    finally:

        print("\n[SYSTEM] Cleaning up")

        stop_event.set()

        # Stop motors before cleanup.
        stop()

        if motor_thread is not None:
            motor_thread.join(timeout=5)

        if sensor_thread is not None:
            sensor_thread.join(timeout=5)

        if gsm_thread is not None:
            gsm_thread.join(timeout=5)

        stop()

        if camera is not None:
            camera.release()

        if dht is not None:

            try:
                dht.exit()
            except Exception:
                pass

        if i2c_bus is not None:

            try:
                i2c_bus.close()
            except Exception:
                pass

        if spi is not None:

            try:
                spi.close()
            except Exception:
                pass

        if gsm is not None:

            try:
                gsm.close()
            except Exception:
                pass

        if gpio_initialized:
            GPIO.cleanup()

        cv2.destroyAllWindows()

        print("[SYSTEM] All resources released")
        print("[SYSTEM] Rescue rover stopped")


# =========================================================
# 24. EXECUTION
# =========================================================

if __name__ == "__main__":

    main()
