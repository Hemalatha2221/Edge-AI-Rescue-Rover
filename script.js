"use strict";

const API_URL = "/api/data";
const REFRESH_INTERVAL = 3000;

let dashboardRefreshTimer = null;
let dashboardCharts = {};

// --------------------------------------------------
// HELPER FUNCTIONS
// --------------------------------------------------

function setText(id, value) {
    const element = document.getElementById(id);

    if (element) {
        element.textContent = value;
    }
}

function displayValue(value, suffix = "") {
    if (value === null || value === undefined || value === "") {
        return "--";
    }

    if (typeof value === "number") {
        return `${value.toFixed(2)}${suffix}`;
    }

    const number = Number(value);

    if (Number.isFinite(number) && String(value).trim() !== "") {
        return `${number.toFixed(2)}${suffix}`;
    }

    return `${value}${suffix}`;
}

function numericValue(value) {
    if (value === null || value === undefined || value === "") {
        return null;
    }

    const number = Number(value);

    return Number.isFinite(number) ? number : null;
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[character]);
}

function formatTimestamp(value) {
    return value ? String(value) : "--";
}


// --------------------------------------------------
// SENSOR MONITORING
// --------------------------------------------------

function updateSensors(data) {
    if (!data) return;

    setText("temperature", displayValue(data.temperature, " °C"));
    setText("humidity", displayValue(data.humidity, " %"));
    setText("gas", displayValue(data.gas));
    setText("irStatus", data.ir_status ?? "Waiting");
    setText("roll", displayValue(data.roll, "°"));
    setText("pitch", displayValue(data.pitch, "°"));
    setText("imuMovement", data.imu_movement ?? "Waiting");
}


// --------------------------------------------------
// GSM MONITORING
// --------------------------------------------------

function updateGSM(data) {
    if (!data) return;

    setText(
        "gsmModemStatus",
        data.modem_connected ? "Connected" : "Disconnected"
    );

    setText("gsmSimStatus", data.sim_status ?? "Unknown");
    setText("gsmNetworkStatus", data.network_status ?? "Unknown");
    setText("gsmSignalStrength", displayValue(data.signal_strength));
    setText("gsmSmsStatus", data.sms_status ?? "Unknown");
    setText("gsmUpdatedAt", formatTimestamp(data.updated_at));
}


// --------------------------------------------------
// RELATIVE LOCATION
// --------------------------------------------------

function updateLocation(data) {
    if (!data) return;

    const x = numericValue(data.x_m ?? data.x);
    const y = numericValue(data.y_m ?? data.y);

    const orientation = numericValue(
        data.orientation_deg ?? data.heading_degrees
    );

    setText(
        "locationStatus",
        data.status ?? data.movement ?? "Waiting"
    );

    setText("locationX", displayValue(x, " m"));
    setText("locationY", displayValue(y, " m"));
    setText("locationOrientation", displayValue(orientation, "°"));

    setText(
        "locationSource",
        data.source ?? data.position_type ?? "Relative estimation"
    );

    setText("locationUpdatedAt", formatTimestamp(data.updated_at));

    const marker = document.getElementById("roverMarker");
    const mapMessage = document.getElementById("locationMapMessage");

    if (!marker) return;

    if (x === null || y === null || orientation === null) {
        marker.style.display = "none";

        if (mapMessage) {
            mapMessage.textContent =
                "Waiting for valid location coordinates.";
        }

        return;
    }

    const displayX = Math.max(-10, Math.min(10, x));
    const displayY = Math.max(-10, Math.min(10, y));

    marker.style.display = "block";
    marker.style.left = `${50 + displayX * 4}%`;
    marker.style.top = `${50 - displayY * 4}%`;

    marker.style.transform =
        `translate(-50%, -50%) rotate(${orientation}deg)`;

    if (mapMessage) {
        mapMessage.textContent =
            `Estimated relative position: X = ${x.toFixed(2)} m, Y = ${y.toFixed(2)} m`;
    }
}


// --------------------------------------------------
// YOLO DETECTION COUNTS
// --------------------------------------------------

function updateDetectionCounts(detections) {
    const counts = {
        mobile: 0,
        immobile: 0,
        injured: 0,
        debris: 0
    };

    if (!Array.isArray(detections)) {
        detections = [];
    }

    detections.forEach(detection => {
        const className = String(
            detection.class_name ?? ""
        ).toLowerCase();

        if (className.includes("immobile")) {
            counts.immobile++;
        } else if (className.includes("mobile")) {
            counts.mobile++;
        } else if (className.includes("injured")) {
            counts.injured++;
        } else if (
            className.includes("debris") ||
            className.includes("object")
        ) {
            counts.debris++;
        }
    });

    setText("mobileCount", counts.mobile);
    setText("immobileCount", counts.immobile);
    setText("injuredCount", counts.injured);
    setText("debrisCount", counts.debris);

    return counts;
}


// --------------------------------------------------
// CAMERA IMAGE GALLERY
// --------------------------------------------------

function updateImageGallery(images) {
    const gallery = document.getElementById("imageGallery");

    if (!gallery) return;

    if (!Array.isArray(images) || images.length === 0) {
        gallery.innerHTML = "<p>Waiting for camera images...</p>";
        setText("imageCount", 0);
        return;
    }

    setText("imageCount", images.length);

    gallery.innerHTML = images.map(image => `
        <div class="gallery-item">
            <img
                src="${escapeHTML(image.url)}"
                alt="Rescue rover camera image"
                loading="lazy"
            >
            <p>${escapeHTML(image.filename)}</p>
        </div>
    `).join("");
}


// --------------------------------------------------
// SENSOR HISTORY TABLE
// --------------------------------------------------

function updateSensorTable(logs) {
    const table = document.getElementById("sensorTable");

    if (!table) return;

    if (!Array.isArray(logs) || logs.length === 0) {
        table.innerHTML =
            '<tr><td colspan="8">Waiting for sensor data...</td></tr>';
        return;
    }

    table.innerHTML = logs.slice().reverse().map(row => `
        <tr>
            <td>${escapeHTML(row.timestamp)}</td>
            <td>${escapeHTML(row.temperature)}</td>
            <td>${escapeHTML(row.humidity)}</td>
            <td>${escapeHTML(row.gas)}</td>
            <td>${escapeHTML(row.ir_status)}</td>
            <td>${escapeHTML(row.roll)}</td>
            <td>${escapeHTML(row.pitch)}</td>
            <td>${escapeHTML(row.imu_movement ?? "--")}</td>
        </tr>
    `).join("");
}


// --------------------------------------------------
// YOLO DETECTION HISTORY TABLE
// --------------------------------------------------

function updateDetectionTable(logs) {
    const table = document.getElementById("detectionTable");

    if (!table) return;

    if (!Array.isArray(logs) || logs.length === 0) {
        table.innerHTML =
            '<tr><td colspan="4">Waiting for detection data...</td></tr>';
        return;
    }

    table.innerHTML = logs.slice().reverse().map(row => {
        const confidence = numericValue(row.confidence);

        const confidenceText = confidence === null
            ? "--"
            : `${(confidence * 100).toFixed(2)}%`;

        return `
            <tr>
                <td>${escapeHTML(row.timestamp)}</td>
                <td>${escapeHTML(row.class_name)}</td>
                <td>${confidenceText}</td>
                <td>${escapeHTML(row.image)}</td>
            </tr>
        `;
    }).join("");
}


// --------------------------------------------------
// CHART CREATION
// --------------------------------------------------

function createLineChart(canvasId, label, color) {
    const canvas = document.getElementById(canvasId);

    if (!canvas || typeof Chart === "undefined") {
        return null;
    }

    return new Chart(canvas, {
        type: "line",

        data: {
            labels: [],

            datasets: [{
                label: label,
                data: [],
                borderColor: color,
                backgroundColor: color,
                tension: 0.3,
                fill: false
            }]
        },

        options: {
            responsive: true,
            maintainAspectRatio: true,
            animation: false,

            scales: {
                y: {
                    beginAtZero: false
                }
            }
        }
    });
}

function initializeCharts() {
    if (typeof Chart === "undefined") {
        console.warn("Chart.js is not loaded.");
        return;
    }

    dashboardCharts.temperature = createLineChart(
        "temperatureChart",
        "Temperature (°C)",
        "#ff7043"
    );

    dashboardCharts.humidity = createLineChart(
        "humidityChart",
        "Humidity (%)",
        "#29b6f6"
    );

    dashboardCharts.gas = createLineChart(
        "gasChart",
        "Gas ADC",
        "#ab47bc"
    );

    const motionCanvas = document.getElementById("motionChart");

    if (motionCanvas) {
        dashboardCharts.motion = new Chart(motionCanvas, {
            type: "line",

            data: {
                labels: [],

                datasets: [
                    {
                        label: "Roll",
                        data: [],
                        borderColor: "#26a69a",
                        tension: 0.3
                    },
                    {
                        label: "Pitch",
                        data: [],
                        borderColor: "#ffa726",
                        tension: 0.3
                    }
                ]
            },

            options: {
                responsive: true,
                animation: false
            }
        });
    }

    const detectionCanvas =
        document.getElementById("detectionChart");

    if (detectionCanvas) {
        dashboardCharts.detection = new Chart(detectionCanvas, {
            type: "doughnut",

            data: {
                labels: [
                    "Mobile Person",
                    "Immobile Person",
                    "Injured Person",
                    "Object / Debris"
                ],

                datasets: [{
                    data: [0, 0, 0, 0],

                    backgroundColor: [
                        "#29b6f6",
                        "#ab47bc",
                        "#ef5350",
                        "#ffa726"
                    ]
                }]
            },

            options: {
                responsive: true
            }
        });
    }
}


// --------------------------------------------------
// LINE CHART UPDATES
// --------------------------------------------------

function updateLineChart(chart, logs, field) {
    if (!chart || !Array.isArray(logs)) return;

    const validLogs = logs.slice(-30);

    chart.data.labels = validLogs.map(row =>
        row.timestamp
            ? String(row.timestamp).split(" ").pop()
            : ""
    );

    chart.data.datasets[0].data = validLogs.map(row =>
        numericValue(row[field])
    );

    chart.update("none");
}

function updateMotionChart(logs) {
    const chart = dashboardCharts.motion;

    if (!chart || !Array.isArray(logs)) return;

    const validLogs = logs.slice(-30);

    chart.data.labels = validLogs.map(row =>
        row.timestamp
            ? String(row.timestamp).split(" ").pop()
            : ""
    );

    chart.data.datasets[0].data = validLogs.map(row =>
        numericValue(row.roll)
    );

    chart.data.datasets[1].data = validLogs.map(row =>
        numericValue(row.pitch)
    );

    chart.update("none");
}

function updateDetectionChart(counts) {
    const chart = dashboardCharts.detection;

    if (!chart) return;

    chart.data.datasets[0].data = [
        counts.mobile,
        counts.immobile,
        counts.injured,
        counts.debris
    ];

    chart.update("none");
}


// --------------------------------------------------
// DASHBOARD REFRESH
// --------------------------------------------------

async function refreshDashboard() {
    try {
        const response = await fetch(API_URL, {
            method: "GET",
            cache: "no-store"
        });

        if (!response.ok) {
            throw new Error(
                `Dashboard API error: ${response.status}`
            );
        }

        const data = await response.json();

        updateSensors(data.sensors);
        updateGSM(data.gsm);
        updateLocation(data.location);

        const counts = updateDetectionCounts(data.detections);

        updateImageGallery(data.images);
        updateSensorTable(data.sensor_logs);
        updateDetectionTable(data.detection_logs);

        updateLineChart(
            dashboardCharts.temperature,
            data.sensor_logs,
            "temperature"
        );

        updateLineChart(
            dashboardCharts.humidity,
            data.sensor_logs,
            "humidity"
        );

        updateLineChart(
            dashboardCharts.gas,
            data.sensor_logs,
            "gas"
        );

        updateMotionChart(data.sensor_logs);
        updateDetectionChart(counts);

        console.log(
            "RESQ-AI dashboard updated:",
            new Date().toLocaleTimeString()
        );

    } catch (error) {
        console.error("Dashboard refresh failed:", error);
    }
}


// --------------------------------------------------
// DASHBOARD INITIALIZATION
// --------------------------------------------------

function initializeDashboard() {
    initializeCharts();

    refreshDashboard();

    if (dashboardRefreshTimer !== null) {
        clearInterval(dashboardRefreshTimer);
    }

    dashboardRefreshTimer = setInterval(
        refreshDashboard,
        REFRESH_INTERVAL
    );

    console.log("RESQ-AI Dashboard Initialized");
}

document.addEventListener(
    "DOMContentLoaded",
    initializeDashboard
);
