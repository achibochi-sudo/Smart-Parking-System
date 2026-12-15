const express = require("express");
const cors = require("cors");
const path = require("path");

const app = express();
const PORT = process.env.PORT || 3000;

app.use(cors());
app.use(express.json());
app.use(express.static(path.join(__dirname, "public")));

/* =========================================================
   [TAMBAHAN] PENGELOLA DETEKSI YOLO PER AREA
   Kamera ON  -> server menjalankan detect_video.py untuk area itu
   Kamera OFF -> server menghentikannya
   ========================================================= */
const { spawn } = require("child_process");

// Lokasi Python (virtual environment) dan script deteksi.
// Bisa diganti lewat environment variable jika folder dipindah.
const PYTHON_BIN =
  process.env.PYTHON_BIN ||
  "/home/hani/Desktop/Coding/smart-parking/.venv/bin/python";
const DETECT_SCRIPT =
  process.env.DETECT_SCRIPT ||
  "/home/hani/Desktop/Coding/smart-parking/detect_video.py";
// Sumber bawaan jika "sumber kamera" area masih kosong
const DEFAULT_SOURCE = "parking_videos/test_video.mp4";

// [TAMBAHAN] Pengaturan kamera tetap per area (1 kamera = 1 area).
// source   : file video (dari folder smart-parking) atau alamat ESP32-CAM
// roi      : false = hitung semua motor di gambar (tanpa ROI)
// interval : jarak antar-deteksi dalam detik
// Area yang tidak tercantum di sini memakai DEFAULT_SOURCE, ROI aktif, 60 detik.
const CAMERA_CONFIG = {
  B: {
    source: "parking_videos/area_b.mp4",
    roi: false,
    interval: 10,
  },
};
// Jarak antar-deteksi (detik)
const DETECT_INTERVAL = process.env.DETECT_INTERVAL || "60";

const detectors = {}; // { areaId: proses Python yang sedang berjalan }

function startDetector(area) {
  if (detectors[area.id]) return; // sudah berjalan

  const config = CAMERA_CONFIG[area.id] || {};
  const source =
    (area.cameraUrl || "").trim() || config.source || DEFAULT_SOURCE;
  const interval = config.interval || DETECT_INTERVAL;
  const args = [
    "-u", // output Python langsung tampil (tidak ditahan)
    DETECT_SCRIPT,
    "--area", area.id,
    "--source", source,
    "--interval", String(interval),
    ...(config.roi === false ? ["--no-roi"] : []),
    "--api", `http://localhost:${PORT}/api/iot/reading`,
    "--no-window",
  ];

  console.log(`[Deteksi ${area.id}] Mulai. Sumber: ${source}`);

  const child = spawn(PYTHON_BIN, args);
  detectors[area.id] = child;
  area.detectionStatus = "berjalan";

  const log = (data) =>
    String(data)
      .split("\n")
      .filter((line) => line.trim())
      .forEach((line) => console.log(`[Deteksi ${area.id}] ${line}`));

  child.stdout.on("data", log);
  child.stderr.on("data", log);

  child.on("error", (err) => {
    console.log(`[Deteksi ${area.id}] Gagal dijalankan: ${err.message}`);
  });

  child.on("exit", (code, signal) => {
    if (detectors[area.id] === child) delete detectors[area.id];
    const stoppedByUs = signal === "SIGTERM";
    area.detectionStatus = stoppedByUs ? "berhenti" : "error";
    console.log(
      `[Deteksi ${area.id}] Berhenti` +
        (stoppedByUs ? "." : ` (kode ${code}). Periksa pesan di atas.`)
    );
  });
}

function stopDetector(areaId) {
  const child = detectors[areaId];
  if (!child) return;
  child.kill("SIGTERM");
}

// Saat server dimatikan (Ctrl + C), hentikan semua proses deteksi
function stopAllDetectors() {
  Object.keys(detectors).forEach(stopDetector);
  // [TAMBAHAN] Tutup database dengan rapi saat server dimatikan
  try {
    if (typeof db !== "undefined") db.close();
  } catch (e) {}
}
process.on("SIGINT", () => {
  stopAllDetectors();
  process.exit(0);
});
process.on("SIGTERM", () => {
  stopAllDetectors();
  process.exit(0);
});
/* ================= AKHIR TAMBAHAN ================= */

/* =========================================================
   [TAMBAHAN] PENYIMPANAN DATA DENGAN SQLITE
   File database: data/smart-parking.db
   - Pengaturan area (nama, kapasitas, warna, aktif) dan kondisi terakhir
     tetap tersimpan walaupun server dimatikan.
   - Riwayat deteksi tersimpan permanen.
   Status kamera ON/OFF sengaja TIDAK disimpan: setiap server menyala,
   semua kamera mulai dari OFF agar deteksi tidak berjalan tanpa disadari.
   ========================================================= */
const fs = require("fs");
const Database = require("better-sqlite3");

const DATA_DIR = path.join(__dirname, "data");
fs.mkdirSync(DATA_DIR, { recursive: true });

const db = new Database(path.join(DATA_DIR, "smart-parking.db"));
db.pragma("journal_mode = WAL"); // lebih aman saat sering menulis

db.exec(`
  CREATE TABLE IF NOT EXISTS areas (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    capacity    INTEGER,
    occupied    INTEGER,
    color       TEXT,
    enabled     INTEGER NOT NULL DEFAULT 1,
    camera_url  TEXT NOT NULL DEFAULT '',
    updated_at  TEXT,
    sort_order  INTEGER NOT NULL DEFAULT 0
  );

  CREATE TABLE IF NOT EXISTS history (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp  TEXT NOT NULL,
    area_id    TEXT NOT NULL,
    area       TEXT NOT NULL,
    capacity   INTEGER NOT NULL,
    occupied   INTEGER NOT NULL,
    available  INTEGER NOT NULL,
    source     TEXT
  );

  CREATE INDEX IF NOT EXISTS idx_history_time ON history (timestamp);
`);

// Isi Area A–I saat database masih kosong (pertama kali dijalankan)
if (db.prepare("SELECT COUNT(*) AS n FROM areas").get().n === 0) {
  const insert = db.prepare(
    "INSERT INTO areas (id, name, color, sort_order) VALUES (?, ?, ?, ?)"
  );
  ["A", "B", "C", "D", "E", "F", "G", "H", "I"].forEach((id, i) =>
    insert.run(id, `Area ${id}`, "#64748b", i)
  );
}

// Data area tetap dipakai di memori (seperti sebelumnya), tapi diambil dari database
const areas = db
  .prepare("SELECT * FROM areas ORDER BY sort_order, id")
  .all()
  .map((row) => ({
    id: row.id,
    name: row.name,
    capacity: row.capacity,
    occupied: row.occupied,
    color: row.color || "#64748b",
    enabled: Boolean(row.enabled),
    cameraEnabled: false,
    cameraUrl: row.camera_url || "",
    detectionStatus: "berhenti",
    updatedAt: row.updated_at,
    lastReadingAt: row.updated_at, // [TAMBAHAN] waktu data deteksi terakhir
  }));

const saveAreaStmt = db.prepare(`
  INSERT INTO areas (id, name, capacity, occupied, color, enabled, camera_url, updated_at, sort_order)
  VALUES (@id, @name, @capacity, @occupied, @color, @enabled, @cameraUrl, @updatedAt, @sortOrder)
  ON CONFLICT(id) DO UPDATE SET
    name = excluded.name,
    capacity = excluded.capacity,
    occupied = excluded.occupied,
    color = excluded.color,
    enabled = excluded.enabled,
    camera_url = excluded.camera_url,
    updated_at = excluded.updated_at
`);

function saveArea(area) {
  saveAreaStmt.run({
    id: area.id,
    name: area.name,
    capacity: Number.isFinite(area.capacity) ? area.capacity : null,
    occupied: Number.isFinite(area.occupied) ? area.occupied : null,
    color: area.color,
    enabled: area.enabled ? 1 : 0,
    cameraUrl: area.cameraUrl || "",
    updatedAt: area.updatedAt,
    sortOrder: areas.indexOf(area) >= 0 ? areas.indexOf(area) : areas.length,
  });
}

const insertHistoryStmt = db.prepare(`
  INSERT INTO history (timestamp, area_id, area, capacity, occupied, available, source)
  VALUES (@timestamp, @areaId, @area, @capacity, @occupied, @available, @source)
`);

// Riwayat disimpan paling sering 1x per menit per area. Angka di dashboard
// tetap diperbarui setiap deteksi (10 detik), tapi database tidak membengkak.
const HISTORY_MIN_GAP_MS =
  Number(process.env.HISTORY_MIN_GAP_SECONDS || 60) * 1000;
const lastHistorySaved = {}; // { areaId: waktu (ms) penyimpanan terakhir }
/* ================= AKHIR TAMBAHAN SQLITE ================= */

function viewArea(area) {
  const valid =
    Number.isFinite(area.capacity) && Number.isFinite(area.occupied);

  return {
    ...area,
    available: valid ? Math.max(0, area.capacity - area.occupied) : null,
    status: !valid
      ? "Belum ada data"
      : area.occupied / area.capacity >= 0.95
      ? "Penuh"
      : area.occupied / area.capacity >= 0.8
      ? "Hampir Penuh"
      : "Tersedia",
    camera: area.cameraEnabled ? "ON" : "OFF",
    // [TAMBAHAN] Status pemantauan untuk monitor & dashboard
    //   "live"         : kamera ON dan data baru masih masuk
    //   "tertunda"     : kamera ON tapi data tidak masuk > STALE_AFTER_SECONDS
    //   "tidak-dipantau": kamera OFF
    monitoring: monitoringState(area),
  };
}

// [TAMBAHAN] Batas data dianggap "tertunda" (detik)
const STALE_AFTER_MS = Number(process.env.STALE_AFTER_SECONDS || 120) * 1000;

function monitoringState(area) {
  if (!area.cameraEnabled) return "tidak-dipantau";

  const last = new Date(area.lastReadingAt || 0).getTime();
  // Baru dinyalakan & belum ada data: beri waktu YOLO memuat model
  const since = Math.max(last, area.cameraOnSince || 0);

  return Date.now() - since > STALE_AFTER_MS ? "tertunda" : "live";
}

app.get("/", (req, res) => {
  res.sendFile(path.join(__dirname, "public", "login.html"));
});

app.get("/api/health", (req, res) => {
  res.json({
    ok: true,
    database: false,
    mode: "memory-only",
  });
});

app.post("/api/login", (req, res) => {
  const { username, password } = req.body || {};

  if (
    username === (process.env.ADMIN_USERNAME || "adminparkir") &&
    password === (process.env.ADMIN_PASSWORD || "UPIparkir2026!")
  ) {
    return res.json({
      ok: true,
      user: {
        username: "adminparkir",
        role: "admin",
        name: "Admin Parkir",
      },
    });
  }

  res.status(401).json({ message: "Username atau password salah." });
});

app.get("/api/areas", (req, res) => {
  res.json(areas.map(viewArea));
});

app.post("/api/areas", (req, res) => {
  const id = String(req.body.id || "")
    .trim()
    .toUpperCase();
  const capacity = Number(req.body.capacity);

  if (
    !/^[A-Z0-9_-]{1,8}$/.test(id) ||
    areas.some((area) => area.id === id) ||
    !req.body.name ||
    !Number.isInteger(capacity) ||
    capacity < 1
  ) {
    return res.status(400).json({
      message: "ID harus unik, nama wajib diisi, dan kapasitas harus valid.",
    });
  }

  const area = {
    id,
    name: String(req.body.name),
    capacity,
    occupied: 0,
    color: /^#[0-9a-f]{6}$/i.test(req.body.color || "")
      ? req.body.color
      : "#64748b",
    enabled: true,
    cameraEnabled: false,
    cameraUrl: "",
    detectionStatus: "berhenti", // [TAMBAHAN]
    updatedAt: new Date().toISOString(),
  };

  areas.push(area);
  saveArea(area); // [TAMBAHAN] simpan ke database
  res.status(201).json(viewArea(area));
});

app.patch("/api/areas/:id", (req, res) => {
  const area = areas.find((item) => item.id === req.params.id.toUpperCase());

  if (!area) {
    return res.status(404).json({ message: "Area tidak ditemukan." });
  }

  if (req.body.name !== undefined) area.name = String(req.body.name);
  if (req.body.enabled !== undefined) area.enabled = Boolean(req.body.enabled);
  if (req.body.color !== undefined) area.color = req.body.color;

  if (req.body.capacity !== undefined) {
    const capacity = Number(req.body.capacity);

    if (!Number.isInteger(capacity) || capacity < 1) {
      return res.status(400).json({
        message: "Kapasitas harus bilangan bulat positif.",
      });
    }

    area.capacity = capacity;

    if (area.occupied !== null) {
      area.occupied = Math.min(area.occupied, capacity);
    }
  }

  if (req.body.cameraUrl !== undefined) {
    const newUrl = String(req.body.cameraUrl);
    const changed = newUrl !== area.cameraUrl;
    area.cameraUrl = newUrl;

    // [TAMBAHAN] Jika sumber diganti saat deteksi berjalan, mulai ulang
    if (changed && detectors[area.id]) {
      const child = detectors[area.id];
      child.once("exit", () => {
        if (area.cameraEnabled) startDetector(area);
      });
      stopDetector(area.id);
    }
  }

  area.updatedAt = new Date().toISOString();
  saveArea(area); // [TAMBAHAN] simpan ke database
  res.json(viewArea(area));
});

app.patch("/api/areas/:id/camera", (req, res) => {
  const area = areas.find((item) => item.id === req.params.id.toUpperCase());

  if (!area) {
    return res.status(404).json({ message: "Area tidak ditemukan." });
  }

  area.cameraEnabled = Boolean(req.body.enabled);
  area.updatedAt = new Date().toISOString();
  if (area.cameraEnabled) area.cameraOnSince = Date.now(); // [TAMBAHAN]

  // [TAMBAHAN] Nyalakan / matikan deteksi YOLO sesuai tombol
  if (area.cameraEnabled) {
    startDetector(area);
  } else {
    stopDetector(area.id);
  }

  res.json(viewArea(area));
});

app.delete("/api/areas/:id", (req, res) => {
  const id = req.params.id.toUpperCase();

  if ("ABCDEFGHI".includes(id) && id.length === 1) {
    return res.status(400).json({
      message: "Area bawaan A–I tidak dapat dihapus.",
    });
  }

  const index = areas.findIndex((area) => area.id === id);

  if (index < 0) {
    return res.status(404).json({ message: "Area tidak ditemukan." });
  }

  stopDetector(id); // [TAMBAHAN]
  areas.splice(index, 1);
  db.prepare("DELETE FROM areas WHERE id = ?").run(id); // [TAMBAHAN]
  res.json({ ok: true });
});

app.post("/api/iot/reading", (req, res) => {
  const id = String(req.body.areaId || "").toUpperCase();
  const area = areas.find((item) => item.id === id);
  const occupied = Number(req.body.occupied);

  if (
    !area ||
    !Number.isFinite(occupied) ||
    occupied < 0 ||
    !Number.isFinite(area.capacity)
  ) {
    return res.status(400).json({
      message:
        "Area harus ada dan kapasitas harus diatur sebelum menerima data.",
    });
  }

  area.occupied = Math.min(Math.round(occupied), area.capacity);
  area.updatedAt = new Date().toISOString();
  area.lastReadingAt = area.updatedAt; // [TAMBAHAN]

  const record = {
    timestamp: area.updatedAt,
    areaId: area.id,
    area: area.name,
    capacity: area.capacity,
    occupied: area.occupied,
    available: area.capacity - area.occupied,
    source: req.body.source || "iot",
  };

  // [TAMBAHAN] Simpan kondisi terakhir area dan riwayat ke database
  saveArea(area);

  const nowMs = Date.now();
  if (
    !lastHistorySaved[area.id] ||
    nowMs - lastHistorySaved[area.id] >= HISTORY_MIN_GAP_MS
  ) {
    insertHistoryStmt.run(record);
    lastHistorySaved[area.id] = nowMs;
  }

  res.status(201).json({ ok: true, record: viewArea(area) });
});

/* [TAMBAHAN] Lengkapi data riwayat dengan tanggal, waktu (WIB), dan status
   agar tabel Riwayat tidak menampilkan "undefined". Data asli tidak diubah. */
function viewRecord(record) {
  const d = new Date(record.timestamp);
  const valid = !Number.isNaN(d.getTime());

  const date = valid
    ? d.toLocaleDateString("en-CA", { timeZone: "Asia/Jakarta" }) // 2026-11-17
    : null;
  const time = valid
    ? d.toLocaleTimeString("en-GB", { timeZone: "Asia/Jakarta", hour12: false }) // 20:45:10
    : null;

  const ratio = record.capacity > 0 ? record.occupied / record.capacity : 0;
  const status =
    ratio >= 0.95 ? "Penuh" : ratio >= 0.8 ? "Hampir Penuh" : "Tersedia";

  return { ...record, date, time, status };
}

app.get("/api/history", (req, res) => {
  // [TAMBAHAN] Filter dari halaman Riwayat (tanggal, area, status)
  const { date, area, status } = req.query;

  const rows = db
    .prepare(
      `SELECT timestamp, area_id AS areaId, area, capacity, occupied, available, source
       FROM history ORDER BY timestamp DESC, id DESC`
    )
    .all()
    .map(viewRecord)
    .filter((r) => !date || r.date === date)
    .filter((r) => !area || r.area === area)
    .filter((r) => !status || r.status === status);

  res.json(rows);
});

// [TAMBAHAN] Gambar hasil deteksi terbaru per area (untuk halaman Data Parkir)
app.get("/api/camera/:id/latest.jpg", (req, res) => {
  const id = String(req.params.id).toUpperCase();

  if (!/^[A-Z0-9_-]{1,8}$/.test(id)) {
    return res.status(400).json({ message: "ID area tidak valid." });
  }

  const file = path.join(
    path.dirname(DETECT_SCRIPT),
    `video_result_area_${id}.jpg`
  );

  res.set("Cache-Control", "no-store");
  res.sendFile(file, (err) => {
    if (err && !res.headersSent) {
      res.status(404).json({ message: "Belum ada gambar deteksi untuk area ini." });
    }
  });
});

// [TAMBAHAN] Cek area mana yang deteksinya sedang berjalan
app.get("/api/detection", (req, res) => {
  res.json(
    areas.map((area) => ({
      id: area.id,
      cameraEnabled: area.cameraEnabled,
      source:
        (area.cameraUrl || "").trim() ||
        (CAMERA_CONFIG[area.id] || {}).source ||
        DEFAULT_SOURCE,
      roi: (CAMERA_CONFIG[area.id] || {}).roi !== false,
      status: area.detectionStatus,
      running: Boolean(detectors[area.id]),
    }))
  );
});

app.listen(PORT, () => {
  console.log(`Smart Parking aktif: http://localhost:${PORT}`);
});
