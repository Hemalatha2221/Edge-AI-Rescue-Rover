RESQ-AI: Edge-AI Powered Autonomous Rescue Rover for Disaster Management

An intelligent, low-cost rescue rover designed to assist disaster response operations through AI-based victim detection, environmental monitoring, obstacle detection and real-time remote monitoring.

📌 Project Overview

During natural disasters, building collapses and other emergency situations, locating victims quickly is one of the most critical challenges faced by rescue teams. Manual search operations can be time-consuming and may expose rescue personnel to hazardous environments.

To address this challenge, RESQ-AI is developed as an Edge-AI-powered autonomous rescue rover that integrates computer vision, embedded systems, sensor technology and wireless communication.

The rover uses a Raspberry Pi 4 Model B as its primary hardware controller. A USB camera captures images of the surrounding environment, which are transmitted to a laptop-hosted AI processing system for YOLO-based victim and debris detection. Environmental and motion-related sensor readings are transmitted to a Flask-based web dashboard for real-time monitoring.

The system is designed to support disaster-site assessment and provide useful information to rescue personnel without depending on cloud-based processing.

🎯 Project Objectives

- Develop a low-cost robotic platform for disaster-site monitoring.
- Implement AI-based detection of mobile, immobile and injured persons.
- Identify surrounding objects and debris using a trained YOLO model.
- Monitor environmental conditions using temperature, humidity and gas sensors.
- Detect nearby obstacles using an IR sensor.
- Monitor rover orientation and movement using an MPU6050 IMU.
- Establish wireless communication using the SIM800L GSM module.
- Develop a web-based dashboard for monitoring sensor readings, AI detections and rover status.
- Explore relative position estimation for rover movement monitoring.

🏗️ System Architecture

The project consists of three major functional units:

1. Hardware and Rover Control Unit

The Raspberry Pi 4 Model B acts as the primary controller. It interfaces with the sensors, motor driver, camera and communication module.

2. Edge-AI Processing Unit

A trained YOLO model performs image-based classification. The model was trained using Ultralytics and PyTorch on a Windows laptop and deployed through a Python-based inference application.

The Raspberry Pi captures images and sends them to the laptop for AI processing over the local network.

3. Web-Based Monitoring Unit

A Flask-based dashboard hosted on the laptop receives sensor readings, communication status, location estimates and AI detection results.

The dashboard displays live measurements, charts, detection counts, captured images and downloadable reports.

🔧 Hardware Components

Component| Purpose
Raspberry Pi 4 Model B| Main rover controller
USB Webcam| Capturing surrounding images
DHT11| Temperature and humidity monitoring
IR Obstacle Sensor| Obstacle detection
Gas Sensor| Environmental gas-level monitoring
MCP3008 ADC| Analog-to-digital conversion for gas sensor
MPU6050| Acceleration, roll and pitch monitoring
SIM800L GSM Module| Cellular communication and SMS functionality
L298N Motor Driver| DC motor control
4 DC Geared Motors| Rover movement
Li-ion Batteries| Power supply
Buck Converter| Voltage regulation
MicroSD Card| Raspberry Pi operating system and storage

💻 Software and Technologies

- Programming Languages: Python, JavaScript, HTML and CSS
- AI and Computer Vision: YOLO, Ultralytics, PyTorch, OpenCV
- Backend Development: Flask
- Data Processing: Pandas
- Visualization: Chart.js
- PDF Generation: ReportLab
- Embedded Platform: Raspberry Pi OS
- Development Environment: Visual Studio Code
- Communication: HTTP-based local network communication and GSM

🤖 AI-Based Victim Detection

A custom YOLO object-detection model was trained using a disaster-related image dataset.

The trained model identifies four classes:

Class ID| Detection Class
0| Mobile Person
1| Immobile Person
2| Injured Person
3| Object / Debris

Model Development

- Dataset preparation and annotation.
- Training and validation using Ultralytics and PyTorch.
- Model evaluation using training and validation results.
- Exported trained weights in "best.pt" format.
- Image inference and annotated image generation using YOLO.

The trained model is used to identify possible victims and surrounding debris from camera images.

📡 Sensor Monitoring and Communication

The rover integrates multiple sensors to monitor its surrounding environment and movement.

Environmental Monitoring

- DHT11 measures temperature and humidity.
- Gas sensor provides analog gas-level readings through the MCP3008 ADC.
- IR sensor detects nearby obstacles.

Motion Monitoring

- MPU6050 provides acceleration measurements.
- Roll and pitch are calculated from accelerometer readings.
- Basic movement status is estimated using acceleration magnitude.

GSM Communication

- SIM800L provides cellular communication.
- The system monitors modem, SIM and network status.
- Signal strength and SMS status are represented on the dashboard.

📍 Relative Location Monitoring

The dashboard includes a relative-position monitoring interface to represent estimated rover coordinates and orientation.

The position is represented using X and Y coordinates relative to an initial reference point (0,0).

This is an estimated position display and is not a GPS-based navigation system. The coordinates are not independently validated as accurate physical positions.

🌐 Web-Based Monitoring Dashboard

A Flask-based web application provides a centralized interface for monitoring rover operations.

Dashboard Features

- Live temperature and humidity readings.
- Gas sensor readings.
- IR obstacle status.
- MPU6050 roll, pitch and movement status.
- GSM modem, SIM and network monitoring.
- Relative rover position and orientation.
- AI detection counts for all four classes.
- Captured and AI-annotated image gallery.
- Sensor history and detection history tables.
- Graphical representation of sensor measurements.
- AI detection distribution chart.
- Sensor CSV and detection CSV downloads.
- PDF system report generation.

The dashboard automatically refreshes its displayed data at regular intervals.

🔄 System Workflow

1. The Raspberry Pi initializes the connected hardware components.
2. Sensors collect environmental and motion-related measurements.
3. The IR sensor monitors nearby obstacles.
4. The camera captures images of the surrounding environment.
5. Captured images are transmitted to the laptop-hosted Flask application.
6. The YOLO model processes the images and identifies the trained detection classes.
7. Annotated images and detection information are stored.
8. Sensor, GSM, location and detection information are made available through the dashboard API.
9. The web dashboard displays the received information for monitoring and analysis.

📂 Project Structure

RESQ-AI-Rescue-Rover/
│
├── raspberry_pi/
│   ├── main.py
│   ├── sensor.py
│   ├── motors.py
│   └── camera.py
│
├── dashboard/
│   ├── app.py
│   ├── requirements.txt
│   │
│   ├── static/
│   │   ├── script.js
│   │   └── style.css
│   │
│   └── templates/
│       └── index.html
│
├── yolo_model/
│   └── best.pt
│
├── documentation/
│   ├── Project_Report.pdf
│   ├── Block_Diagram.png
│   └── Flowchart.png
│
├── project_photos/
│
├── .gitignore
└── README.md

Note: This is the recommended logical folder structure. Include only files that are actually present and used in your final implementation.

⚙️ Software Setup

1. Clone the Repository

git clone https://github.com/Hemalatha2221/Edge-AI-Rescue-Rover.git

2. Navigate to the Dashboard Directory

cd Edge-AI-Rescue-Rover

3. Create a Python Virtual Environment

python -m venv .venv

Activate it on Windows:

.venv\Scripts\activate

4. Install Dependencies

pip install -r dashboard/requirements.txt

5. Start the Flask Dashboard

cd dashboard
python app.py

6. Open the Dashboard

Open the following address in your browser:

http://127.0.0.1:5000

For Raspberry Pi integration, configure the laptop's local network IP address in the Raspberry Pi communication scripts.

Note: The trained "best.pt" model must be placed in the location expected by the Flask application. Hardware operation also requires the Raspberry Pi, connected components and their respective configurations.

🚀 Applications

- Disaster response and rescue operations.
- Post-earthquake building assessment.
- Search-and-rescue assistance.
- Hazardous-environment monitoring.
- Remote environmental inspection.
- Robotics and embedded AI applications.

🔮 Future Enhancements

- Integration of GPS or other validated localization techniques where suitable.
- Improved autonomous navigation and path planning.
- Enhanced victim-condition assessment.
- Optimization of AI inference for deployment directly on embedded hardware.
- Improved wireless communication and remote monitoring.
- Integration of additional environmental sensors.
- Extended testing in simulated disaster environments.

👩‍💻 Project Development

Developed as an Electronics and Communication Engineering major project.

Project Title: Edge-AI Powered Autonomous Rescue Rover for Disaster Management

Primary Platform: Raspberry Pi 4 Model B

AI Framework: Ultralytics YOLO and PyTorch

Dashboard Framework: Flask

Project Focus: Embedded Systems | Edge AI | Computer Vision | Robotics | Sensor Integration | IoT

---

RESQ-AI — Combining Embedded Systems, Artificial Intelligence and Robotics to Support Disaster Rescue Operations.
