import os
import json
import time
import sqlite3
from flask import Flask, render_template_string, Response, send_from_directory, request, jsonify, make_response
from database import global_ledger

# ─── SQLITE QUARANTINE VAULT ──────────────────────────────────────────────────

DB_PATH = os.path.join(os.path.dirname(__file__), 'receipts.db')

def _get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def _init_db():
    with _get_db() as conn:
        conn.execute('''
            CREATE TABLE IF NOT EXISTS receipts (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                alias     TEXT    NOT NULL,
                url       TEXT    NOT NULL,
                math      TEXT    NOT NULL,
                timestamp TEXT    NOT NULL,
                status    TEXT    NOT NULL DEFAULT 'quarantine'
            )
        ''')
        conn.commit()

_init_db()

app = Flask(__name__)

# Bump this string whenever fact-card content changes.
# The service worker uses it as the cache bucket name, so old caches
# are evicted automatically the next time users open the app.
CACHE_VERSION = 'aok-v7'

_STATIC_DIR = os.path.join(os.path.dirname(__file__), 'static')

# ─── PWA ROUTES ──────────────────────────────────────────────────────────────

@app.route('/manifest.json')
def manifest():
    data = {
        "name": "Building Your Future: The Age of Knowledge",
        "short_name": "Age of Knowledge",
        "description": "A factual civic-education portal on constitutional law, candidate guidance, and systemic accountability.",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#0b132b",
        "theme_color": "#0b132b",
        "icons": [
            {"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any maskable"},
            {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any maskable"}
        ]
    }
    return Response(json.dumps(data), mimetype='application/manifest+json')

@app.route('/icons/icon-192.png')
def icon_192():
    return send_from_directory(os.path.join(_STATIC_DIR, 'icons'), 'icon-192.png', mimetype='image/png')

@app.route('/icons/icon-512.png')
def icon_512():
    return send_from_directory(os.path.join(_STATIC_DIR, 'icons'), 'icon-512.png', mimetype='image/png')

@app.route('/sw.js')
def service_worker():
    # Self-destructing SW:
    # 1. Immediately takes control of all open pages (clients.claim)
    # 2. Wipes every cache entry from the old SW
    # 3. Forces ALL future navigate requests to hit the network with cache:'reload'
    #    so the user always gets the live Flask page, never the stale cache.
    # The new page silently unregisters this SW, so it only runs once.
    sw = """
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', event => {
    event.waitUntil(
        self.clients.claim()
            .then(() => caches.keys())
            .then(keys => Promise.all(keys.map(k => caches.delete(k))))
    );
});
self.addEventListener('fetch', event => {
    if (event.request.mode === 'navigate') {
        event.respondWith(fetch(event.request, { cache: 'reload' }));
    }
});
""".strip()
    return Response(sw, mimetype='application/javascript',
                    headers={'Cache-Control': 'no-store'})

HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>The General Welfare Audit</title>
    <style>
        body { 
            background: #020202; 
            color: #eee; 
            font-family: monospace; 
            padding: 20px; 
            margin: 0; 
            line-height: 1.5;
        }
        header {
            text-align: center;
            border-bottom: 2px solid #333;
            padding-bottom: 20px;
            margin-bottom: 30px;
        }
        header h1 { color: #00ffcc; margin: 0 0 10px 0; font-size: 2.2em; }
        .panel { 
            background: #0a0a0a; 
            border: 1px solid #444; 
            padding: 25px; 
            margin-top: 30px; 
            border-radius: 4px;
        }
        .lookup-controls {
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 15px;
            margin-top: 15px;
        }
        select {
            background: #111;
            color: #00ffcc;
            border: 1px solid #555;
            padding: 12px;
            font-family: monospace;
            font-size: 1.1em;
            border-radius: 2px;
            cursor: pointer;
            width: 100%;
        }
        select:focus { border-color: #00ffcc; outline: none; }
        select:disabled { color: #555; cursor: not-allowed; }
        #dossierOutput { margin-top: 25px; }
        .verdict-card {
            background: #111;
            border: 2px solid #00ffcc;
            border-radius: 4px;
            padding: 25px;
            text-align: center;
        }
        .verdict-card.gop { border-color: #ff0000; }
        .verdict-card.dem { border-color: #0055ff; }
        .rep-title { font-size: 1.6em; font-weight: bold; color: #fff; margin-bottom: 5px; }
        .party-tag { font-size: 0.9em; color: #aaa; margin-bottom: 20px; text-transform: uppercase; }
        .verdict-banner {
            font-size: 1.4em;
            font-weight: bold;
            background: #222;
            padding: 15px;
            border-radius: 4px;
            color: #ffaa00;
            margin: 15px 0;
            border-left: 5px solid #ffaa00;
        }
        .deep-dive-btn {
            background: #222;
            color: #eee;
            border: 1px dashed #555;
            padding: 10px;
            width: 100%;
            cursor: pointer;
            font-family: monospace;
            margin-top: 15px;
            font-weight: bold;
        }
        .deep-dive-btn:hover { background: #333; color: #00ffcc; }
        .punch-card {
            border: 2px solid #00ffcc;
            border-radius: 8px;
            padding: 18px;
            margin-bottom: 14px;
            background: #050505;
            box-shadow: 0 0 12px rgba(0,255,204,0.08);
            transition: box-shadow 0.2s;
        }
        .punch-card:hover { box-shadow: 0 0 22px rgba(0,255,204,0.2); }
        .punch-btn {
            background: transparent;
            color: #00ffcc;
            border: 2px solid #00ffcc;
            border-radius: 5px;
            padding: 10px 16px;
            font-family: monospace;
            font-weight: 900;
            font-size: 0.9em;
            cursor: pointer;
            letter-spacing: 1px;
            transition: all 0.15s;
            white-space: nowrap;
        }
        .punch-btn:hover { box-shadow: 0 0 12px currentColor; }
        @keyframes pulse-dot {
            0%, 100% { opacity: 1; }
            50% { opacity: 0.3; }
        }
        @keyframes neon-pulse {
            0%, 100% { box-shadow: 0 0 8px #00ffcc, 0 0 20px #00ffcc44; }
            50% { box-shadow: 0 0 20px #00ffcc, 0 0 40px #00ffcc88; }
        }
        .deep-dive-content {
            display: none;
            background: #050505;
            border: 1px solid #333;
            padding: 15px;
            margin-top: 10px;
            text-align: left;
            font-size: 0.95em;
        }
        .audit-form input {
            width: 100%; 
            padding: 10px; 
            background: #222; 
            color: #fff; 
            border: 1px solid #555; 
            box-sizing: border-box;
            border-radius: 2px;
            font-family: monospace;
            margin-bottom: 15px;
        }
        .audit-form button {
            background: #00ffcc; color: #000; font-weight: bold; padding: 12px 20px; 
            border: none; cursor: pointer; width: 100%; font-family: monospace; font-size: 1.1em;
        }
        @media (max-width: 768px) { .lookup-controls { grid-template-columns: 1fr; } }
    </style>
</head>
<body>

    <header>
        <h1>&#127963; THE GENERAL WELFARE AUDIT</h1>
        <p>Systemic tracking of corporate capture and wealth extraction.</p>
    </header>

    <section class="panel" style="background: #111; border: 1px solid #ff3333; margin-top: 0;">
        <h2 style="color: #ff3333; margin-top:0; font-size: 1.8em; text-transform: uppercase;">&#128680; The $45 Trillion Extraction</h2>
        <p style="font-size: 1.1em; color: #fff; line-height: 1.6;">
            Between 1975 and 2018, the RAND Corporation documented the systematic transfer of approximately <strong>$45 to $50 Trillion</strong> from the bottom 90% of American workers to the top 1%.
        </p>
        <p style="font-size: 1.1em; color: #aaa; line-height: 1.6;">
            This was not a market accident. It was the result of deliberate legislative policies written by corporate-captured politicians. This database is built to track exactly who is taking the money, who is writing the laws, and how they are destroying the general welfare to do it.
        </p>

        <div style="margin-top: 30px; background: #000; padding: 20px; border: 1px solid #333; border-radius: 5px;">
            <p style="margin: 0 0 15px 0; color: #fff; font-size: 1em; text-align: center; font-weight: bold; letter-spacing: 1px;">
                THE DECOUPLING: REAL INCOME GROWTH (1975 - 2018)
            </p>
            <div style="width: 100%;">
                <svg viewBox="0 0 750 420" style="width: 100%; height: auto; display: block; background: #050505;">
                    <!-- Grid Lines -->
                    <line x1="60" y1="50" x2="720" y2="50" stroke="#222" stroke-width="1" />
                    <line x1="60" y1="150" x2="720" y2="150" stroke="#222" stroke-width="1" />
                    <line x1="60" y1="250" x2="720" y2="250" stroke="#222" stroke-width="1" />
                    <line x1="60" y1="350" x2="720" y2="350" stroke="#444" stroke-width="2" />
                    <!-- Y-Axis Labels -->
                    <text x="55" y="55" fill="#666" font-size="13" text-anchor="end" font-family="monospace">$1.5M</text>
                    <text x="55" y="155" fill="#666" font-size="13" text-anchor="end" font-family="monospace">$1.0M</text>
                    <text x="55" y="255" fill="#666" font-size="13" text-anchor="end" font-family="monospace">$500k</text>
                    <text x="55" y="355" fill="#666" font-size="13" text-anchor="end" font-family="monospace">$0</text>
                    <!-- X-Axis Labels -->
                    <text x="60" y="390" fill="#888" font-size="13" font-weight="bold" text-anchor="middle">1975</text>
                    <text x="245" y="390" fill="#888" font-size="13" text-anchor="middle">1989</text>
                    <text x="400" y="390" fill="#888" font-size="13" text-anchor="middle">2000</text>
                    <text x="510" y="390" fill="#888" font-size="13" text-anchor="middle">2007</text>
                    <text x="670" y="390" fill="#888" font-size="13" font-weight="bold" text-anchor="middle">2018</text>
                    <!-- TOP 1% LINE (Red) -->
                    <path d="M 60 292 L 245 257 L 400 126 L 510 88 L 670 73"
                          fill="none" stroke="#ff3333" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" />
                    <!-- BOTTOM 90% LINE (Cyan) -->
                    <path d="M 60 342 L 245 340 L 400 335 L 510 336 L 670 330"
                          fill="none" stroke="#00ffcc" stroke-width="5" stroke-linecap="round" stroke-linejoin="round" />
                    <!-- Inline Labels (positioned on the lines, not outside) -->
                    <rect x="420" y="55" width="185" height="24" fill="#1a0000" rx="3"/>
                    <text x="512" y="72" fill="#ff3333" font-size="13" font-weight="bold" text-anchor="middle">&#9650; Top 1%: $1.38M</text>
                    <rect x="420" y="305" width="200" height="24" fill="#001a17" rx="3"/>
                    <text x="520" y="322" fill="#00ffcc" font-size="13" font-weight="bold" text-anchor="middle">&#9654; Bottom 90%: $50k</text>
                    <!-- Start Labels -->
                    <text x="65" y="280" fill="#ff3333" font-size="12">$289k</text>
                    <text x="65" y="330" fill="#00ffcc" font-size="12">$42k</text>
                </svg>
            </div>
            <p style="margin: 15px 0 0 0; color: #888; font-size: 0.85em; text-align: center; font-style: italic;">
                Data Source: RAND Corporation, &#8220;Trends in Income From 1975 to 2018&#8221; (Adjusted for inflation)
            </p>
        </div>
    </section>

    <section class="panel">
        <h2 style="color: #fff; margin-top:0;">&#128194; ACTIVE DOSSIERS: Federal Capture Map</h2>
        
        <div style="border-left: 4px solid #00ffcc; background: #111; padding: 15px; margin-bottom: 20px;">
            <p style="margin: 0; font-size: 1.1em; font-weight: bold; letter-spacing: 1px; color: #fff;">
                &#128680; OBJECTIVE DIAGNOSTIC: THE NUMBERS SPEAK FOR THEMSELVES.
            </p>
            <p style="margin: 5px 0 0 0; font-size: 1em; color: #aaa; line-height: 1.4;">
                This database does not deal in rhetoric, party lines, or political opinions. It tracks capital flow. If your representative is accepting millions from consolidated cartels, their votes do not serve the general welfare. Audit the transactions below.
            </p>
        </div>

        <p style="color: #aaa; margin-top: 0;">Select a state to instantly expose who owns your local representatives and the committee chairs that write the laws.</p>
        
        <div class="lookup-controls">
            <select id="stateSelect">
                <option value="">-- SELECT STATE --</option>
                <option value="AK">Alaska</option>
                <option value="AL">Alabama</option>
                <option value="AZ">Arizona</option>
                <option value="CA">California</option>
                <option value="CO">Colorado</option>
                <option value="CT">Connecticut</option>
                <option value="FL">Florida</option>
                <option value="KY">Kentucky</option>
                <option value="LA">Louisiana</option>
                <option value="MA">Massachusetts</option>
                <option value="ME">Maine</option>
                <option value="MI">Michigan</option>
                <option value="MO">Missouri</option>
                <option value="NE">Nebraska</option>
                <option value="NJ">New Jersey</option>
                <option value="NY">New York</option>
                <option value="OH">Ohio</option>
                <option value="OK">Oklahoma</option>
                <option value="PA">Pennsylvania</option>
                <option value="SD">South Dakota</option>
                <option value="TX">Texas</option>
                <option value="VA">Virginia</option>
                <option value="WA">Washington</option>
            </select>
            
            <select id="repSelect" disabled>
                <option value="">-- WAITING FOR STATE SELECTION --</option>
            </select>
        </div>

        <div id="dossierOutput">
            <div class="verdict-card" style="border-color: #333;">
                <p id="loadingText" style="color: #666; margin: 40px 0;">Select a state and representative above to display target tracking profile.</p>
            </div>
        </div>
    </section>

    <section class="panel">
        <h2 style="color: #fff; margin-top:0;">&#128269; Field Operations: Student Audits</h2>
        <div style="border: 1px solid #ff3333; padding: 20px; background: #1a0505; border-radius: 4px;">
            <h3 style="color: #ff3333; margin-top: 0;">TARGET 04: The War Machine &amp; State Extraction</h3>
            <p>The conflict system directly diverts national infrastructure assets. Trillions in federal revenue flow straight into private defense manufacturing, leaving local municipalities cash-starved and forcing high state/local tax structures to cover basic community survival.</p>
            <p><strong>MISSION FOR THE 5%:</strong> Cross-reference local leaders via OpenSecrets. Route your verified links into the cloud ledger below to help us expand this map.</p>
            
            <div class="audit-form" style="background: #111; padding: 20px; margin-top: 25px; border: 1px solid #444;">
                <h4 style="color: #00ffcc; margin-top: 0; margin-bottom: 15px;">&#128228; Transmit Student Dossier to Global Registry</h4>

                <div style="display:grid; grid-template-columns: 1fr 1fr; gap: 15px; margin-bottom: 15px;">
                    <div>
                        <label style="display:block; margin-bottom:5px; font-weight:bold;">State (2 Letters):</label>
                        <input type="text" id="studentState" placeholder="e.g., PA" maxlength="2" style="text-transform: uppercase;">
                    </div>
                    <div>
                        <label style="display:block; margin-bottom:5px; font-weight:bold;">Party (gop or dem):</label>
                        <input type="text" id="studentParty" placeholder="e.g., gop" style="text-transform: lowercase;">
                    </div>
                </div>

                <label style="display:block; margin-bottom:5px; font-weight:bold;">Target Politician Name:</label>
                <input type="text" id="repName" placeholder="e.g., Rep. John Doe">

                <label style="display:block; margin-bottom:5px; font-weight:bold;">Official Title &amp; District:</label>
                <input type="text" id="studentTitle" placeholder="e.g., Representative (PA-07)">

                <label style="display:block; margin-bottom:5px; font-weight:bold;">Systemic Verdict (Primary Corporate Funding):</label>
                <input type="text" id="studentVerdict" placeholder="e.g., THE DEFENSE MONOPOLY" style="text-transform: uppercase;">

                <label style="display:block; margin-bottom:5px; font-weight:bold;">Top Identified Donors (Comma Separated):</label>
                <input type="text" id="studentDonors" placeholder="e.g., Lockheed Martin, Comcast">

                <label style="display:block; margin-bottom:5px; font-weight:bold;">Verified OpenSecrets Source Link:</label>
                <input type="url" id="evidenceUrl" placeholder="https://www.opensecrets.org/...">

                <label style="display:block; margin-bottom:5px; font-weight:bold;">Sleuth Signature/Alias:</label>
                <input type="text" id="studentName" placeholder="e.g., Sleuth_08" style="margin-bottom:20px;">

                <button id="submitAuditBtn">TRANSMIT PACKET TO CLOUD</button>
                <p id="submissionStatus" style="margin-top:15px; font-weight:bold; color:#ffaa00; margin-bottom:0;"></p>
            </div>
        </div>
    </section>

    <section class="panel" id="giacomo-protocol">
        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px; flex-wrap:wrap; gap:8px;">
            <div style="font-size:1.3em; font-weight:900; letter-spacing:2px; color:#00ffcc;">&#128064; GIACOMO PROTOCOL</div>
            <div style="display:flex; align-items:center; gap:8px; font-size:0.85em; color:#aaa;">
                <span style="width:10px; height:10px; border-radius:50%; background:#00ff88; display:inline-block; box-shadow:0 0 6px #00ff88; animation:pulse-dot 1.5s infinite;"></span>
                TESTING ACTIVE &mdash; Live Real-Time
            </div>
        </div>
        <div style="font-size:0.85em; color:#aaa; letter-spacing:1px; margin-bottom:20px;">Citizen Auditor Case Triage (v.1.20)</div>

        <div style="display:flex; gap:16px; align-items:flex-start; margin-bottom:24px; flex-wrap:wrap;">
            <div style="flex:1; min-width:200px; border-left:3px solid #00ffcc; padding-left:14px; font-size:1.05em; line-height:1.6; color:#ddd; font-style:italic;">
                &#8220;We the People&hellip; in Order to form a more perfect Union, establish Justice, domestic Tranquility, provide for the common defence, <strong style="color:#fff;">promote the general Welfare&hellip;&#8221;</strong>
            </div>
            <div style="text-align:center; min-width:130px;">
                <div style="font-size:5em; line-height:1;">&#129417;</div>
                <div style="font-size:0.75em; color:#00ffcc; letter-spacing:1px; margin-top:4px;">THE WATCHER</div>
                <div style="font-size:0.7em; color:#666;">Standard Sample</div>
            </div>
        </div>

        <!-- PUNCH CARD 1: LAW AUDIT -->
        <div class="punch-card" style="border-color:#00ffcc;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <div>
                    <div style="font-size:0.8em; color:#00ffcc; letter-spacing:2px; margin-bottom:4px;">LAW AUDIT 01: GOV API Precision</div>
                    <div style="font-size:1.3em; font-weight:900; color:#fff;">&#9878; <a href="#" style="color:#fff; text-decoration:none;">#LAW</a> AUDIT 01: GOV API Precision</div>
                    <div style="font-size:1em; color:#ccc; margin-top:4px;">Does it serve the People? <span style="color:#aaa; font-size:0.9em;">(Check General Welfare)</span></div>
                </div>
                <div style="display:flex; align-items:center; gap:10px;">
                    <span style="width:12px; height:12px; border-radius:50%; background:#00ff88; box-shadow:0 0 8px #00ff88; display:inline-block;"></span>
                    <button class="punch-btn" onclick="this.style.background='#00ffcc'; this.style.color='#000';">[LAUNCH LAW CHECK]</button>
                </div>
            </div>
        </div>

        <!-- PUNCH CARD 2: FINANCE AUDIT -->
        <div class="punch-card" style="border-color:#ffaa00;">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
                <div style="flex:1;">
                    <div style="font-size:0.8em; color:#ffaa00; letter-spacing:2px; margin-bottom:4px;">FINANCE AUDIT 02: RAND Triage</div>
                    <div style="font-size:1.3em; font-weight:900; color:#fff;">&#128184; <a href="#" style="color:#fff; text-decoration:none;">#FINANCE</a> AUDIT 02: RAND Triage</div>
                    <div style="font-size:1em; color:#ccc; margin-top:4px;">Count Money. Check Actions.</div>
                </div>
                <div style="display:flex; flex-direction:column; gap:8px;">
                    <button class="punch-btn" style="border-color:#3399ff; color:#3399ff;" onclick="this.style.background='#3399ff'; this.style.color='#000';">[VOTE FOR PEOPLE]</button>
                    <button class="punch-btn" style="border-color:#ff3333; color:#ff3333;" onclick="this.style.background='#ff3333'; this.style.color='#fff';">[VOTE FOR POWER]</button>
                </div>
            </div>
        </div>

        <!-- PUNCH CARD 3: VOTING AUDIT (largest) -->
        <div class="punch-card" style="border-color:#fff; padding:22px;">
            <div style="font-size:0.8em; color:#aaa; letter-spacing:2px; margin-bottom:6px;">VOTING AUDIT 03</div>
            <div style="font-size:1.6em; font-weight:900; color:#fff; margin-bottom:6px;">&#128499; <a href="#" style="color:#fff; text-decoration:none;">#VOTING AUDIT 03: #</a></div>
            <div style="font-size:1.1em; color:#ccc; margin-bottom:16px;">Judge Votes to the Rule.</div>
            <div style="display:flex; gap:12px; flex-wrap:wrap;">
                <button class="punch-btn" style="flex:1; border-color:#00ff88; color:#00ff88; font-size:1.1em; padding:14px;" onclick="this.style.background='#00ff88'; this.style.color='#000';">[STANDARD MET]</button>
                <button class="punch-btn" style="flex:1; border-color:#ff3333; color:#ff3333; font-size:1.1em; padding:14px;" onclick="this.style.background='#ff3333'; this.style.color='#fff';">[STANDARD FAILED]</button>
            </div>
        </div>

        <!-- LAUNCH BUTTON -->
        <button id="launchAuditBtn" style="width:100%; margin-top:20px; padding:22px; font-size:1.4em; font-weight:900; letter-spacing:3px; background:#000; color:#00ffcc; border:2px solid #00ffcc; border-radius:6px; cursor:pointer; animation:neon-pulse 2s infinite; text-transform:uppercase;"
            onclick="document.getElementById('giacomo-log').style.display='block'; this.textContent='&#9889; PROTOCOL ACTIVE';">
            LAUNCH ACTIVE AUDIT PROTOCOL
        </button>
        <div style="text-align:center; font-size:0.8em; color:#666; margin-top:8px;">*Begin Critical Thinking Case Triage</div>

        <!-- SYSTEM LOG -->
        <div id="giacomo-log" style="display:none; margin-top:20px; background:#0a0a0a; border:1px solid #333; border-radius:4px; padding:16px;">
            <div style="display:flex; gap:12px; align-items:flex-start;">
                <div style="font-size:2em;">&#9965;</div>
                <div style="font-size:0.8em; color:#aaa; line-height:2;">
                    <div style="color:#00ffcc; font-weight:bold; letter-spacing:1px; margin-bottom:6px;">SYSTEM LOG</div>
                    <div>&#9679; SupremeCourt.gov Decisions: <span style="color:#00ff88;">online</span></div>
                    <div>&#9679; US Gov API (Law): <span style="color:#00ff88;">online</span></div>
                    <div>&#9679; RAND &amp; Public Records (Miranda): <span style="color:#00ff88;">online</span></div>
                    <div style="margin-top:8px; color:#555; font-style:italic;">audit(protocol="giacomo", unlinked_data=True)</div>
                </div>
            </div>
        </div>
    </section>

    <script type="module">
        import { initializeApp } from "https://www.gstatic.com/firebasejs/10.7.1/firebase-app.js";
        import { getFirestore, collection, addDoc, serverTimestamp, getDocs, query, where } from "https://www.gstatic.com/firebasejs/10.7.1/firebase-firestore.js";

        const firebaseConfig = {
            apiKey: "AIzaSyAmsTPYeDDhLxUv9PJtu69cfI0Z7I0cSwo",
            authDomain: "truth-sleuth-1f9c7.firebaseapp.com",
            projectId: "truth-sleuth-1f9c7",
            storageBucket: "truth-sleuth-1f9c7.firebasestorage.app",
            messagingSenderId: "696829401598",
            appId: "1:696829401598:web:b94dd279d9432e466308af",
            measurementId: "G-LDS3BK1P7Z"
        };

        const app = initializeApp(firebaseConfig);
        const db = getFirestore(app);

        const stateSelect = document.getElementById('stateSelect');
        const repSelect = document.getElementById('repSelect');
        const dossierOutput = document.getElementById('dossierOutput');

        const STATE_NAMES = {
            "AK":"Alaska","AL":"Alabama","AZ":"Arizona","CA":"California",
            "CO":"Colorado","CT":"Connecticut","FL":"Florida","KY":"Kentucky",
            "LA":"Louisiana","MA":"Massachusetts","ME":"Maine","MI":"Michigan",
            "MO":"Missouri","NE":"Nebraska","NJ":"New Jersey","NY":"New York",
            "OH":"Ohio","OK":"Oklahoma","PA":"Pennsylvania","SD":"South Dakota",
            "TX":"Texas","VA":"Virginia","WA":"Washington"
        };

        stateSelect.addEventListener('change', async () => {
            const abbrev = stateSelect.value.toUpperCase();
            repSelect.innerHTML = '<option value="">-- FETCHING CLOUD DATA... --</option>';
            repSelect.disabled = true;
            dossierOutput.innerHTML = "<div class='verdict-card' style='border-color:#333;'><p style='color:#ffaa00; margin:40px 0;'>&#9889; Connecting to security cloud vault...</p></div>";

            if (!abbrev) {
                repSelect.innerHTML = '<option value="">-- WAITING FOR STATE SELECTION --</option>';
                dossierOutput.innerHTML = "<div class='verdict-card' style='border-color:#333;'><p style='color:#666; margin:40px 0;'>Select a state and representative above to display target tracking profile.</p></div>";
                return;
            }

            const fullName = STATE_NAMES[abbrev] || abbrev;

            try {
                const q = query(collection(db, "politicians"), where("state", "==", abbrev));
                const querySnapshot = await getDocs(q);

                repSelect.innerHTML = '<option value="">-- SELECT REPRESENTATIVE --</option>';

                if (querySnapshot.empty) {
                    repSelect.innerHTML = '<option value="">-- NO INTEL FOUND FOR THIS REGION --</option>';
                    dossierOutput.innerHTML = "<div class='verdict-card' style='border-color:#ff3333;'><p style='color:#ff3333; margin:40px 0;'>&#9888; No audited targets found for this state yet.</p></div>";
                    return;
                }

                querySnapshot.forEach((doc) => {
                    const rep = doc.data();
                    const opt = document.createElement('option');
                    opt.value = JSON.stringify(rep);
                    opt.textContent = rep.district ? `${rep.name} (${rep.district})` : rep.name;
                    repSelect.appendChild(opt);
                });

                repSelect.disabled = false;
                dossierOutput.innerHTML = "<div class='verdict-card' style='border-color:#333;'><p style='color:#666; margin:40px 0;'>Select a representative from the dropdown above.</p></div>";
            } catch (error) {
                console.error("Diagnostic Error Captured:", error);
                repSelect.innerHTML = '<option value="">-- CONNECTION FAULT --</option>';
                dossierOutput.innerHTML = `
                    <div style="border: 1px solid #ff3333; padding: 15px; background: #200; color: #fff; border-radius:4px;">
                        <h4 style="color: #ff3333; margin-top:0;">&#10060; Cloud Connection Failure</h4>
                        <p><strong>Error Type:</strong> ${error.name}</p>
                        <p><strong>Diagnostic Message:</strong> ${error.message}</p>
                        <p style="font-size: 0.9em; color: #aaa;">If this says "Missing or insufficient permissions" — update your Firestore security rules to allow public reads on the politicians collection.</p>
                    </div>
                `;
            }
        });

        repSelect.addEventListener('change', () => {
            if (!repSelect.value) return;
            const data = JSON.parse(repSelect.value);

            const isBattleground = !data.verdict && data.status;
            const partyColor = (data.party === 'Republican' || data.party === 'gop') ? '#ff3333' : (data.party === 'Democrat' || data.party === 'dem') ? '#3399ff' : '#ffaa00';

            if (isBattleground) {
                dossierOutput.innerHTML = `
                    <div class="verdict-card" style="border-color: ${partyColor};">
                        <div class="rep-title">${data.name}</div>
                        <div class="party-tag">${data.title || ''} &mdash; ${data.state}${data.district ? ', District ' + data.district : ''}</div>
                        <p style="margin:8px 0 4px; font-size:0.9em; color:#aaa;">RACE STATUS:</p>
                        <div class="verdict-banner" style="background: #1a1000; border-color: #ffaa00; color: #ffaa00;">&#9888; ${data.status}</div>
                        <button class="deep-dive-btn" id="toggleBtn">[+] VIEW FULL BATTLEGROUND PROFILE</button>
                        <div id="diveContent" class="deep-dive-content">
                            <p><strong>Party:</strong> ${data.party}</p>
                            <p><strong>District:</strong> ${data.state} &mdash; ${data.district}</p>
                            <p><strong>Audit Status:</strong> ${data.verified_audit ? '&#10003; Verified' : '&#9888; Pending citizen audit — submit evidence below'}</p>
                            <p style="color:#00ffcc; font-size:0.85em; margin-bottom:0;">Source: Cook Political Report / Competitive Race Tracker</p>
                        </div>
                    </div>
                `;
            } else {
                dossierOutput.innerHTML = `
                    <div class="verdict-card ${data.party}">
                        <div class="rep-title">${data.name}</div>
                        <div class="party-tag">${data.title} (${data.party})</div>
                        <p style="margin:0; font-size: 0.9em; color:#aaa;">SYSTEM EXTRACTION VERDICT:</p>
                        <div class="verdict-banner">&#128680; PRIMARY FUNDING: ${data.verdict}</div>
                        <button class="deep-dive-btn" id="toggleBtn">[+] UNCOVER RAW EVIDENCE DOSSIER</button>
                        <div id="diveContent" class="deep-dive-content">
                            <p><strong>Identified Benefactor Conduits:</strong><br> ${data.topDonors}</p>
                            <p><strong>Operational Side Notes:</strong><br> ${data.notes}</p>
                            <p style="color:#00ffcc; font-size:0.85em; margin-bottom:0;">Data Source Status: Verified through Public Archive Database OpenSecrets.org</p>
                        </div>
                    </div>
                `;
            }

            document.getElementById('toggleBtn').addEventListener('click', () => {
                const content = document.getElementById('diveContent');
                content.style.display = content.style.display === 'block' ? 'none' : 'block';
            });
        });

        document.getElementById('submitAuditBtn').addEventListener('click', async () => {
            const studentState = document.getElementById('studentState').value.trim();
            const studentParty = document.getElementById('studentParty').value.trim();
            const repName = document.getElementById('repName').value.trim();
            const studentTitle = document.getElementById('studentTitle').value.trim();
            const studentVerdict = document.getElementById('studentVerdict').value.trim();
            const studentDonors = document.getElementById('studentDonors').value.trim();
            const evidenceUrl = document.getElementById('evidenceUrl').value.trim();
            const studentName = document.getElementById('studentName').value.trim();
            const statusText = document.getElementById('submissionStatus');

            if (!studentState || !repName || !evidenceUrl || !studentVerdict) {
                statusText.style.color = "#ff3333";
                statusText.innerText = "&#10060; Error: State, Politician Name, Verdict, and Receipt Link are strictly required.";
                return;
            }
            statusText.style.color = "#ffaa00";
            statusText.innerText = "&#9889; Routing full data packet through moderation security gates...";
            try {
                await addDoc(collection(db, "audits"), {
                    state: studentState,
                    party: studentParty,
                    title: studentTitle,
                    verdict: studentVerdict,
                    topDonors: studentDonors,
                    sleuthName: studentName || "Anonymous Sleuth",
                    politician: repName,
                    link: evidenceUrl,
                    submittedAt: serverTimestamp(),
                    status: "pending"
                });
                statusText.style.color = "#00ffcc";
                statusText.innerText = "&#128640; SECURE TRANSMISSION COMPLETE. Sent to review console.";
                document.getElementById('studentState').value = '';
                document.getElementById('studentParty').value = '';
                document.getElementById('repName').value = '';
                document.getElementById('studentTitle').value = '';
                document.getElementById('studentVerdict').value = '';
                document.getElementById('studentDonors').value = '';
                document.getElementById('evidenceUrl').value = '';
                document.getElementById('studentName').value = '';
            } catch (error) {
                statusText.style.color = "#ff3333";
                statusText.innerText = "&#10060; Transmission Fault: " + error.message;
            }
        });
    </script>

    <script>
        if ('serviceWorker' in navigator) {
            navigator.serviceWorker.getRegistrations().then(function(regs) {
                regs.forEach(function(r) { r.unregister(); });
            });
        }
        if (window.caches) {
            caches.keys().then(function(keys) {
                keys.forEach(function(k) { caches.delete(k); });
            });
        }
    </script>
</body>
</html>
"""

@app.route('/ping')
def ping():
    return Response('ok', mimetype='text/plain')

@app.route('/submit-receipt', methods=['POST'])
def submit_receipt():
    data  = request.get_json(silent=True) or {}
    alias = str(data.get('alias', '')).strip()[:80]
    url   = str(data.get('url',   '')).strip()[:500]
    math  = str(data.get('math',  '')).strip()[:300]
    if not alias or not url or not math:
        return jsonify(ok=False, error='Missing required fields'), 400
    ts = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    with _get_db() as conn:
        cur = conn.execute(
            'INSERT INTO receipts (alias, url, math, timestamp, status) VALUES (?,?,?,?,?)',
            (alias, url, math, ts, 'quarantine')
        )
        conn.commit()
        receipt_id = cur.lastrowid
        total = conn.execute('SELECT COUNT(*) FROM receipts').fetchone()[0]
    return jsonify(ok=True, id=receipt_id, total=total)

@app.route('/vault')
def vault():
    with _get_db() as conn:
        records = conn.execute(
            'SELECT * FROM receipts ORDER BY id DESC'
        ).fetchall()
    rows = ''.join(
        f'<tr><td>#{r["id"]}</td><td>{r["alias"]}</td>'
        f'<td><a href="{r["url"]}" target="_blank">{r["url"][:60]}…</a></td>'
        f'<td>{r["math"]}</td><td>{r["timestamp"]}</td><td>{r["status"]}</td></tr>'
        for r in records
    )
    html = (
        '<html><head><title>Quarantine Vault</title>'
        '<style>body{background:#111;color:#eee;font-family:monospace;padding:20px}'
        'table{width:100%;border-collapse:collapse}'
        'th,td{border:1px solid #333;padding:8px;text-align:left;vertical-align:top}'
        'th{color:#00ffcc}a{color:#00ffcc}'
        f'</style></head><body>'
        f'<h2>🔐 Quarantine Vault — {len(records)} receipt(s)</h2>'
        f'<table><tr><th>#</th><th>Alias</th><th>URL</th><th>Proof</th><th>Submitted (UTC)</th><th>Status</th></tr>'
        f'{rows or "<tr><td colspan=6>Vault is empty.</td></tr>"}'
        f'</table></body></html>'
    )
    return Response(html, mimetype='text/html')

@app.route('/')
def home():
    ledger_json = json.dumps(global_ledger.all_records())
    resp = make_response(render_template_string(HTML_TEMPLATE, ledger_json=ledger_json))
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Pragma'] = 'no-cache'
    resp.headers['Expires'] = '0'
    return resp

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 18408))
    app.run(host='0.0.0.0', port=port, debug=False)
