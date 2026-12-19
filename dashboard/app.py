"""
Aditya V2X SDV Dashboard — V2X Communication and Vehicle Decision System
Dataset : DAIR-V2X-Seq / MOSAIC-Barnim  |  270 frames
TX : veh_25  →  Pluto usb:1.5.5
RX : veh_26  ←  Pluto usb:1.6.5
"""

import json
from collections import deque
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st
from streamlit_autorefresh import st_autorefresh

# ── PAGE CONFIG ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Aditya V2X SDV Dashboard",
    page_icon="📡",
    layout="wide",
)
_tick = st_autorefresh(interval=2000, key="v2x_main")

# ── PATHS ─────────────────────────────────────────────────────────────────────
PROJECT  = Path(__file__).resolve().parent.parent
DATASET  = PROJECT / "hardware_evaluation" / "dair_v2x_dataset.json"
LOG_NAME = "log-20261005-151719-AdityaV2X"

# ── LOAD DATASET ──────────────────────────────────────────────────────────────
@st.cache_data(ttl=30)
def load_data():
    if not DATASET.exists():
        return pd.DataFrame()
    return pd.DataFrame(json.loads(DATASET.read_text()))

df = load_data()
if df.empty:
    st.error("❌ Dataset not found — run the dataset generator first.")
    st.stop()

frame_idx = _tick % len(df)
row       = df.iloc[frame_idx]

# ── SESSION STATE ─────────────────────────────────────────────────────────────
if "log" not in st.session_state:
    st.session_state.log = deque(maxlen=200)
if "pdr_w" not in st.session_state:
    st.session_state.pdr_w = deque(maxlen=20)

_pkt_ok = float(row.ber_theory) < 1e-4
st.session_state.pdr_w.append(1 if _pkt_ok else 0)
_pdr = sum(st.session_state.pdr_w) / len(st.session_state.pdr_w) * 100

st.session_state.log.append({
    "Simulation Time (s)": f"{float(row.sim_time_s):.3f}",
    "Receiver":            str(row.vehicle_rx),
    "Sender":              str(row.vehicle_tx),
    "Distance (m)":        round(float(row.distance_m), 2),
    "Risk":                str(row.risk),
    "Decision":            str(row.decision),
})
log_df = pd.DataFrame(list(st.session_state.log)[::-1])

# ── HELPERS ───────────────────────────────────────────────────────────────────
_RISK_COLOR = {"CRITICAL": "#e74c3c", "WARNING":  "#f39c12", "NORMAL":   "#2ecc71"}
_RISK_RGB   = {"CRITICAL": "231,76,60","WARNING": "243,156,18","NORMAL":  "46,204,113"}
_DEC_BG     = {"CRITICAL": "#4a0a0a",  "WARNING":  "#4a3b00",  "NORMAL":  "#0a3a1a",
               "EMERGENCY_BRAKE": "#4a0a0a", "SLOW_DOWN": "#4a3b00", "CONTINUE": "#0a3a1a"}
_DEC_LABEL  = {"EMERGENCY_BRAKE": "🚨 EMERGENCY BRAKE",
               "SLOW_DOWN":       "⚠️  SLOW DOWN",
               "CONTINUE":        "✅  SAFE — CONTINUE"}

risk     = str(row.risk)
decision = str(row.decision)
color    = _RISK_COLOR[risk]
dec_lbl  = _DEC_LABEL.get(decision, decision)
dec_bg   = _DEC_BG.get(decision, _DEC_BG[risk])

# ── 2D BIRD-EYE SIMULATION (HTML5 Canvas) ─────────────────────────────────────
def birdeye_html(row, frame_idx: int, tick: int, pdr: float) -> str:
    dist    = float(row.distance_m)
    spd_tx  = float(row.speed_tx_mps) * 3.6
    spd_rx  = float(getattr(row, "speed_rx_mps", 0.0)) * 3.6
    _risk   = str(row.risk)
    _color  = _RISK_COLOR[_risk]
    _rgb    = _RISK_RGB[_risk]
    snr     = float(row.snr_db)
    ber_s   = f"{float(row.ber_theory):.2e}"
    msg     = str(row.msg_type)
    _dec    = _DEC_LABEL.get(str(row.decision), str(row.decision))
    # Precompute colour variants (avoid complex nested f-strings)
    # TX blue palette
    tx_body = "#2471a3"; tx_light = "#5dade2"; tx_dark = "#1a5276"; tx_roof = "#154360"
    # RX orange/amber palette
    rx_body = "#ca6f1e"; rx_light = "#e59866"; rx_dark = "#7e5109"; rx_roof = "#6e2f0a"

    return f"""<canvas id="be{tick}" width="860" height="300"
  style="width:100%;border-radius:8px;background:#0d1117;display:block"></canvas>
<script>(function(){{
  var C=document.getElementById('be{tick}');
  if(!C)return;
  var ctx=C.getContext('2d'),W=C.width,H=C.height;

  /* roundRect polyfill */
  if(!ctx.roundRect){{ctx.roundRect=function(x,y,w,h,r){{
    this.beginPath();this.moveTo(x+r,y);this.lineTo(x+w-r,y);
    this.arcTo(x+w,y,x+w,y+r,r);this.lineTo(x+w,y+h-r);
    this.arcTo(x+w,y+h,x+w-r,y+h,r);this.lineTo(x+r,y+h);
    this.arcTo(x,y+h,x,y+h-r,r);this.lineTo(x,y+r);
    this.arcTo(x,y,x+r,y,r);this.closePath();return this;
  }};}}

  var DIST={dist:.1f},SPD_TX={spd_tx:.1f},SPD_RX={spd_rx:.1f};
  var RISK='{_risk}',COLOR='{_color}',RGB='{_rgb}';
  var SNR={snr:.2f},BER='{ber_s}',MSG='{msg}';
  var FRAME={frame_idx},PDR={pdr:.0f},DEC='{_dec}';

  var t=0,roadOff=0,sigPh=0;
  var RY=H*0.20,RH=H*0.58,MID;

  function init(){{MID=RY+RH/2;}}

  /* ── ROAD ── */
  function road(){{
    ctx.fillStyle='#0a160a';ctx.fillRect(0,0,W,RY);
    ctx.fillStyle='#0a160a';ctx.fillRect(0,RY+RH,W,H-RY-RH);
    var g=ctx.createLinearGradient(0,RY,0,RY+RH);
    g.addColorStop(0,'#1c1c1c');g.addColorStop(0.5,'#242424');g.addColorStop(1,'#1c1c1c');
    ctx.fillStyle=g;ctx.fillRect(0,RY,W,RH);
    /* white edge lines */
    ctx.strokeStyle='#ddd';ctx.lineWidth=2.5;
    ctx.beginPath();ctx.moveTo(0,RY+3);ctx.lineTo(W,RY+3);ctx.stroke();
    ctx.beginPath();ctx.moveTo(0,RY+RH-3);ctx.lineTo(W,RY+RH-3);ctx.stroke();
    /* yellow centre dashes */
    ctx.save();ctx.strokeStyle='rgba(255,210,0,0.85)';ctx.lineWidth=2.5;
    ctx.setLineDash([40,28]);ctx.lineDashOffset=-(roadOff%68);
    ctx.beginPath();ctx.moveTo(0,MID);ctx.lineTo(W,MID);ctx.stroke();ctx.restore();
    /* faint lane guides */
    ctx.save();ctx.strokeStyle='rgba(255,255,255,0.12)';ctx.lineWidth=1.5;
    ctx.setLineDash([22,38]);ctx.lineDashOffset=-(roadOff%60);
    [RY+RH*0.26,RY+RH*0.74].forEach(function(y){{
      ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(W,y);ctx.stroke();
    }});ctx.restore();
  }}

  /* ── V2X RF BEAM ── */
  function beam(tx,rx){{
    /* dashed link */
    ctx.save();ctx.strokeStyle='rgba('+RGB+',0.35)';ctx.lineWidth=2;
    ctx.setLineDash([10,7]);
    ctx.beginPath();ctx.moveTo(tx,MID);ctx.lineTo(rx,MID);ctx.stroke();ctx.restore();
    /* expanding rings from TX */
    for(var ri=0;ri<5;ri++){{
      var rp=((sigPh/90+ri*0.2)%1.0);
      ctx.strokeStyle='rgba('+RGB+','+(( 1-rp)*0.55)+')';ctx.lineWidth=1.5;
      ctx.beginPath();ctx.arc(tx,MID,rp*72,0,Math.PI*2);ctx.stroke();
    }}
    /* glowing packet */
    var pf=(sigPh%90)/90.0;
    var px=tx+(rx-tx)*pf;
    ctx.fillStyle=COLOR;ctx.shadowColor=COLOR;ctx.shadowBlur=14;
    ctx.beginPath();ctx.arc(px,MID,5.5,0,Math.PI*2);ctx.fill();ctx.shadowBlur=0;
    /* channel info */
    ctx.fillStyle='rgba(255,255,255,0.4)';ctx.font='9px monospace';ctx.textAlign='center';
    ctx.fillText('915 MHz BPSK  |  SNR '+SNR.toFixed(1)+' dB  |  '+MSG,(tx+rx)/2,MID-26);
  }}

  /* ── DISTANCE BRACKET ── */
  function distLine(tx,rx){{
    var dy=RY-20;
    ctx.strokeStyle=COLOR;ctx.lineWidth=1.5;
    ctx.beginPath();ctx.moveTo(rx,dy);ctx.lineTo(tx,dy);ctx.stroke();
    ctx.beginPath();ctx.moveTo(rx,dy-5);ctx.lineTo(rx,dy+5);ctx.stroke();
    ctx.beginPath();ctx.moveTo(tx,dy-5);ctx.lineTo(tx,dy+5);ctx.stroke();
    ctx.fillStyle=COLOR;ctx.font='bold 11px monospace';ctx.textAlign='center';
    ctx.fillText(DIST.toFixed(0)+' m',(tx+rx)/2,dy-9);
  }}

  /* ══════════════════════════════════════════════════════════════════
     REALISTIC TOP-DOWN CAR  (bird-eye / satellite view)
     Layers: shadow → wheel-wells → body → hood/trunk shading →
             roof cabin → windshields → side-windows → door-seam →
             wing-mirrors → alloy wheels (spokes) → headlights →
             tail-lights → antenna
  ══════════════════════════════════════════════════════════════════ */
  function realisticCar(cx, cy, isTX) {{
    /* colour palette */
    var bc = isTX ? '{tx_body}' : '{rx_body}';
    var lc = isTX ? '{tx_light}' : '{rx_light}';
    var dc = isTX ? '{tx_dark}'  : '{rx_dark}';
    var rc = isTX ? '{tx_roof}'  : '{rx_roof}';
    var wc = 'rgba(140,215,255,0.62)';

    ctx.save();
    ctx.translate(cx, cy);

    /* -- geometry constants -- */
    var L=86, W=36, hL=43, hW=18;
    var hoodLine =  hL*0.44;   /* x where hood ends   (cabin front) */
    var trunkLine= -hL*0.38;   /* x where trunk starts(cabin rear ) */
    var wAxF =  hL*0.56;       /* front axle x  */
    var wAxR = -hL*0.52;       /* rear  axle x  */
    var wSide=  hW+3;          /* wheel centre y (outside body)     */

    /* 1 ── GROUND SHADOW ─────────────────────────────────────────── */
    var sg=ctx.createRadialGradient(3,5,0,3,5,hL*0.9);
    sg.addColorStop(0,'rgba(0,0,0,0.55)');
    sg.addColorStop(1,'rgba(0,0,0,0)');
    ctx.fillStyle=sg;
    ctx.beginPath();ctx.ellipse(3,5,hL*0.82,hW*0.5,0,0,Math.PI*2);ctx.fill();

    /* 2 ── WHEEL WELLS (dark recesses behind body) ───────────────── */
    ctx.fillStyle='#0e0e0e';
    [[wAxF,-wSide],[wAxF,wSide],[wAxR,-wSide],[wAxR,wSide]].forEach(function(p){{
      ctx.beginPath();ctx.ellipse(p[0],p[1],12,8.5,0,0,Math.PI*2);ctx.fill();
    }});

    /* 3 ── MAIN BODY (bezier silhouette) ────────────────────────── */
    var bg=ctx.createLinearGradient(0,-hW,0,hW);
    bg.addColorStop(0,lc);
    bg.addColorStop(0.35,bc);
    bg.addColorStop(0.65,bc);
    bg.addColorStop(1,dc);

    ctx.beginPath();
    /* front-top → front-bottom → rear-bottom → rear-top  (car faces right) */
    ctx.moveTo(hL-10,-hW+2);
    ctx.quadraticCurveTo(hL+2,-hW+2,hL+2,-hW+9);  /* front-top corner    */
    ctx.lineTo(hL+2,hW-9);
    ctx.quadraticCurveTo(hL+2,hW-2,hL-10,hW-2);   /* front-bottom corner */
    ctx.lineTo(-hL+11,hW);
    ctx.quadraticCurveTo(-hL,hW,-hL,hW-11);        /* rear-bottom corner  */
    ctx.lineTo(-hL,-hW+11);
    ctx.quadraticCurveTo(-hL,-hW,-hL+11,-hW);      /* rear-top corner     */
    ctx.lineTo(hL-10,-hW+2);
    ctx.closePath();
    ctx.fillStyle=bg;ctx.fill();
    ctx.strokeStyle='rgba(0,0,0,0.55)';ctx.lineWidth=0.9;ctx.stroke();

    /* 4 ── HOOD shading + centre ridge ──────────────────────────── */
    var hg=ctx.createLinearGradient(hoodLine,0,hL,0);
    hg.addColorStop(0,'rgba(255,255,255,0.0)');
    hg.addColorStop(0.4,'rgba(255,255,255,0.09)');
    hg.addColorStop(1,'rgba(0,0,0,0.18)');
    ctx.fillStyle=hg;
    ctx.beginPath();ctx.rect(hoodLine,-hW+2,hL+2-hoodLine,W-4);ctx.fill();
    var rg=ctx.createLinearGradient(hoodLine,0,hL,0);
    rg.addColorStop(0,'rgba(255,255,255,0)');
    rg.addColorStop(0.5,'rgba(255,255,255,0.45)');
    rg.addColorStop(1,'rgba(255,255,255,0.1)');
    ctx.strokeStyle=rg;ctx.lineWidth=2;
    ctx.beginPath();ctx.moveTo(hoodLine+3,0);ctx.lineTo(hL,0);ctx.stroke();

    /* 5 ── TRUNK shading ─────────────────────────────────────────── */
    var tg=ctx.createLinearGradient(-hL,0,trunkLine,0);
    tg.addColorStop(0,'rgba(0,0,0,0.25)');tg.addColorStop(1,'rgba(0,0,0,0)');
    ctx.fillStyle=tg;
    ctx.beginPath();ctx.rect(-hL+1,-hW+2,trunkLine-(-hL+1),W-4);ctx.fill();

    /* 6 ── ROOF / CABIN ──────────────────────────────────────────── */
    var rW2=hoodLine-trunkLine, rX2=trunkLine, rH2=hW*0.76;
    var rfg=ctx.createLinearGradient(rX2,-rH2,rX2+rW2,rH2);
    rfg.addColorStop(0,'rgba(255,255,255,0.20)');
    rfg.addColorStop(0.3,rc);
    rfg.addColorStop(0.75,dc);
    rfg.addColorStop(1,'rgba(0,0,0,0.3)');
    ctx.fillStyle=rfg;
    ctx.beginPath();ctx.roundRect(rX2,-rH2,rW2,rH2*2,4);ctx.fill();
    ctx.strokeStyle='rgba(0,0,0,0.3)';ctx.lineWidth=0.7;ctx.stroke();
    /* roof specular gloss */
    ctx.fillStyle='rgba(255,255,255,0.13)';
    ctx.beginPath();ctx.ellipse(rX2+rW2*0.33,-rH2*0.3,rW2*0.26,rH2*0.28,0,0,Math.PI*2);ctx.fill();

    /* 7 ── FRONT WINDSHIELD ─────────────────────────────────────── */
    var wsF=hoodLine, wsR=hoodLine-hL*0.17;
    var wsg=ctx.createLinearGradient(wsR,-hW*0.68,wsF,hW*0.68);
    wsg.addColorStop(0,wc);wsg.addColorStop(0.5,'rgba(190,238,255,0.72)');wsg.addColorStop(1,wc);
    ctx.fillStyle=wsg;
    ctx.beginPath();
    ctx.moveTo(wsF-1,-hW*0.68);ctx.lineTo(wsF+2,-hW*0.62);
    ctx.lineTo(wsF+2,hW*0.62);ctx.lineTo(wsF-1,hW*0.68);
    ctx.lineTo(wsR+1,hW*0.72);ctx.lineTo(wsR+1,-hW*0.72);
    ctx.closePath();ctx.fill();
    /* windshield glare */
    ctx.fillStyle='rgba(255,255,255,0.20)';
    ctx.beginPath();
    ctx.moveTo(wsF,  -hW*0.66);ctx.lineTo(wsF+2,-hW*0.60);
    ctx.lineTo(wsF+2,-hW*0.05);ctx.lineTo(wsF,  -hW*0.05);
    ctx.closePath();ctx.fill();

    /* 8 ── REAR WINDOW ───────────────────────────────────────────── */
    var rwF=trunkLine+hL*0.16, rwR=trunkLine;
    ctx.fillStyle='rgba(110,190,235,0.52)';
    ctx.beginPath();
    ctx.moveTo(rwF+1,-hW*0.72);ctx.lineTo(rwF+1,hW*0.72);
    ctx.lineTo(rwR-1,hW*0.68);ctx.lineTo(rwR-1,-hW*0.68);
    ctx.closePath();ctx.fill();

    /* 9 ── SIDE WINDOW STRIPS ────────────────────────────────────── */
    ctx.fillStyle='rgba(110,200,240,0.32)';
    ctx.beginPath();ctx.rect(rX2+2,-hW+1,rW2-4,2.8);ctx.fill();
    ctx.beginPath();ctx.rect(rX2+2,hW-3.8,rW2-4,2.8);ctx.fill();

    /* 10 ── DOOR SEAM (vertical crease line) ────────────────────── */
    ctx.strokeStyle='rgba(0,0,0,0.22)';ctx.lineWidth=0.9;
    ctx.beginPath();ctx.moveTo(0,-hW+1.5);ctx.lineTo(0,hW-1.5);ctx.stroke();

    /* 11 ── WING MIRRORS ─────────────────────────────────────────── */
    [[hL*0.5,-hW-5.5],[hL*0.5,hW+5.5]].forEach(function(m){{
      var mg=ctx.createLinearGradient(m[0]-5,m[1],m[0]+5,m[1]);
      mg.addColorStop(0,lc);mg.addColorStop(1,dc);
      ctx.fillStyle=mg;
      ctx.beginPath();ctx.ellipse(m[0],m[1],6,3,0,0,Math.PI*2);ctx.fill();
      ctx.strokeStyle='rgba(0,0,0,0.5)';ctx.lineWidth=0.6;ctx.stroke();
      /* mirror glass */
      ctx.fillStyle='rgba(150,220,255,0.4)';
      ctx.beginPath();ctx.ellipse(m[0]+0.5,m[1],3.5,1.8,0,0,Math.PI*2);ctx.fill();
    }});

    /* 12 ── ALLOY WHEELS ─────────────────────────────────────────── */
    [[wAxF,-wSide],[wAxF,wSide],[wAxR,-wSide],[wAxR,wSide]].forEach(function(wp){{
      var wx=wp[0],wy=wp[1];
      var tR=11,tyH=7.5,rimR=7;
      /* tyre rubber */
      ctx.fillStyle='#1a1a1a';
      ctx.beginPath();ctx.ellipse(wx,wy,tR,tyH,0,0,Math.PI*2);ctx.fill();
      /* tread grooves */
      ctx.strokeStyle='rgba(55,55,55,0.9)';ctx.lineWidth=0.8;
      for(var ti=-3;ti<=3;ti++){{
        ctx.beginPath();ctx.moveTo(wx+ti*3,wy-tyH+1.5);ctx.lineTo(wx+ti*3,wy+tyH-1.5);ctx.stroke();
      }}
      /* rim face gradient */
      var rg2=ctx.createRadialGradient(wx-2,wy-2,0,wx,wy,rimR);
      rg2.addColorStop(0,'#e0e0e0');rg2.addColorStop(0.4,'#aaa');
      rg2.addColorStop(0.8,'#777');rg2.addColorStop(1,'#555');
      ctx.fillStyle=rg2;
      ctx.beginPath();ctx.ellipse(wx,wy,rimR,rimR*0.68,0,0,Math.PI*2);ctx.fill();
      /* 5-spoke alloys */
      ctx.strokeStyle='rgba(210,210,210,0.88)';ctx.lineWidth=1.5;
      for(var sp=0;sp<5;sp++){{
        var ang=sp*Math.PI*2/5-Math.PI/2;
        ctx.beginPath();ctx.moveTo(wx,wy);
        ctx.lineTo(wx+Math.cos(ang)*rimR*0.82,wy+Math.sin(ang)*rimR*0.68*0.82);
        ctx.stroke();
      }}
      /* brake caliper (red dot between spokes) */
      ctx.fillStyle='rgba(200,10,10,0.7)';
      ctx.beginPath();ctx.arc(wx+rimR*0.4,wy,2,0,Math.PI*2);ctx.fill();
      /* centre cap */
      var cc=ctx.createRadialGradient(wx-0.5,wy-0.5,0,wx,wy,2.5);
      cc.addColorStop(0,'#eee');cc.addColorStop(1,'#888');
      ctx.fillStyle=cc;
      ctx.beginPath();ctx.arc(wx,wy,2.5,0,Math.PI*2);ctx.fill();
    }});

    /* 13 ── HEADLIGHTS (LED strips, front = right side) ─────────── */
    ctx.fillStyle='rgba(255,255,200,0.96)';
    ctx.shadowColor='rgba(255,255,160,0.9)';ctx.shadowBlur=9;
    ctx.beginPath();ctx.roundRect(hL-4,-hW+2,8,4.5,2);ctx.fill();
    ctx.beginPath();ctx.roundRect(hL-4,hW-6.5,8,4.5,2);ctx.fill();
    /* DRL accent strip */
    ctx.strokeStyle='rgba(255,255,160,0.5)';ctx.lineWidth=1.5;
    ctx.beginPath();ctx.moveTo(hL-2,-hW+8);ctx.lineTo(hL-2,-hW+15);ctx.stroke();
    ctx.beginPath();ctx.moveTo(hL-2,hW-8);ctx.lineTo(hL-2,hW-15);ctx.stroke();
    ctx.shadowBlur=0;

    /* 14 ── TAIL LIGHTS (LED strips, rear = left side) ──────────── */
    ctx.fillStyle='rgba(255,20,20,0.95)';
    ctx.shadowColor='rgba(255,0,0,0.75)';ctx.shadowBlur=8;
    ctx.beginPath();ctx.roundRect(-hL-4,-hW+2,8,4.5,2);ctx.fill();
    ctx.beginPath();ctx.roundRect(-hL-4,hW-6.5,8,4.5,2);ctx.fill();
    ctx.strokeStyle='rgba(255,80,80,0.42)';ctx.lineWidth=1.5;
    ctx.beginPath();ctx.moveTo(-hL+2,-hW+8);ctx.lineTo(-hL+2,-hW+15);ctx.stroke();
    ctx.beginPath();ctx.moveTo(-hL+2,hW-8);ctx.lineTo(-hL+2,hW-15);ctx.stroke();
    ctx.shadowBlur=0;

    /* 15 ── TX ANTENNA ───────────────────────────────────────────── */
    if(isTX){{
      ctx.strokeStyle='rgba(255,255,255,0.8)';ctx.lineWidth=1.6;
      ctx.beginPath();ctx.moveTo(rX2+rW2*0.42,-hW);ctx.lineTo(rX2+rW2*0.42,-hW-20);ctx.stroke();
      var aa=0.35+0.65*Math.abs(Math.sin(t*0.2));
      ctx.fillStyle='rgba(255,55,55,'+aa+')';
      ctx.shadowColor='#ff3333';ctx.shadowBlur=11;
      ctx.beginPath();ctx.arc(rX2+rW2*0.42,-hW-20,4.5,0,Math.PI*2);ctx.fill();
      ctx.shadowBlur=0;
    }}

    ctx.restore();
  }}  /* end realisticCar */

  /* ── VEHICLE LABEL TAG ───────────────────────────────────────────── */
  function label(x,above,line1,line2,col){{
    var lY=above ? MID-70 : MID+58;
    ctx.fillStyle='rgba(5,10,20,0.85)';
    ctx.beginPath();ctx.roundRect(x-72,lY-25,144,37,5);ctx.fill();
    ctx.fillStyle=col;ctx.font='bold 10px monospace';ctx.textAlign='center';
    ctx.fillText(line1,x,lY-10);
    ctx.fillStyle='#999';ctx.font='9px monospace';ctx.fillText(line2,x,lY+3);
  }}

  /* ── HUD ─────────────────────────────────────────────────────────── */
  function hud(){{
    ctx.fillStyle='rgba(0,0,0,0.80)';ctx.fillRect(0,0,W,30);
    ctx.fillStyle=COLOR;ctx.beginPath();ctx.roundRect(W/2-155,4,310,22,11);ctx.fill();
    ctx.fillStyle=(RISK==='NORMAL')?'#000':'#fff';
    ctx.font='bold 12px sans-serif';ctx.textAlign='center';
    ctx.fillText(DEC+'  |  '+DIST.toFixed(0)+' m',W/2,19);
    ctx.fillStyle='#555';ctx.font='9px monospace';
    ctx.textAlign='left';ctx.fillText('Frame #'+FRAME,8,19);
    ctx.textAlign='right';ctx.fillText('PDR '+PDR+'%  |  BER '+BER,W-8,19);
    ctx.fillStyle=COLOR;ctx.beginPath();ctx.roundRect(W-100,34,95,22,4);ctx.fill();
    ctx.fillStyle=(RISK==='NORMAL')?'#000':'#fff';
    ctx.font='bold 10px monospace';ctx.textAlign='center';ctx.fillText(RISK,W-52,49);
    ctx.fillStyle='rgba(0,0,0,0.75)';ctx.fillRect(0,H-27,W,27);
    ctx.fillStyle='#5dade2';ctx.font='10px monospace';ctx.textAlign='left';
    ctx.fillText('📡 Pluto TX  usb:1.5.5  |  veh_25  |  '+SPD_TX.toFixed(1)+' km/h',10,H-9);
    ctx.fillStyle='#e59866';ctx.textAlign='right';
    ctx.fillText('veh_26  |  Pluto RX  usb:1.6.5  |  '+SPD_RX.toFixed(1)+' km/h  📡',W-10,H-9);
  }}

  /* ── MAIN LOOP ───────────────────────────────────────────────────── */
  function loop(){{
    t++;roadOff+=SPD_TX*0.048+0.55;sigPh++;
    ctx.clearRect(0,0,W,H);road();
    var txX=W-140;
    var rxX=Math.max(110,txX-Math.min(Math.max(DIST,30),500)*(W-300)/500);
    beam(txX,rxX);distLine(txX,rxX);
    realisticCar(txX,MID,true);
    label(txX,true,'V1 TX — veh_25','Pluto usb:1.5.5','#5dade2');
    realisticCar(rxX,MID,false);
    label(rxX,false,'V2 RX — veh_26','Pluto usb:1.6.5','#e59866');
    hud();
    requestAnimationFrame(loop);
  }}
  init();loop();
}})();</script>"""


# ═══════════════════════════════════════════════════════════════════════════════
# DASHBOARD LAYOUT
# ═══════════════════════════════════════════════════════════════════════════════

# ── TITLE ─────────────────────────────────────────────────────────────────────
st.markdown(
    "<h1 style='margin-bottom:2px'>Aditya V2X SDV Dashboard</h1>"
    "<p style='color:#8b949e;margin-top:0;font-size:1.05em'>"
    "V2X Communication and Vehicle Decision System</p>",
    unsafe_allow_html=True,
)
st.divider()

# ── STATS ROW ─────────────────────────────────────────────────────────────────
c1, c2, c3 = st.columns(3)
c1.metric("Log Status", "FOUND")
c2.metric("V2X Events Loaded", len(df))
c3.metric("Simulation Log", LOG_NAME)
st.caption(
    "Refreshes every 2 seconds. Reads DAIR-V2X-Seq / MOSAIC-Barnim dataset "
    f"and displays up to 200 latest events. | Frame {frame_idx+1}/{len(df)}"
)
st.divider()

# ── 2D BIRD-EYE VIEW ──────────────────────────────────────────────────────────
st.markdown("### 🛩️ 2D Bird-Eye View Simulation")
st.components.v1.html(
    birdeye_html(row, frame_idx, _tick, _pdr),
    height=310,
    scrolling=False,
)
st.divider()

# ── LATEST V2X EVENT ──────────────────────────────────────────────────────────
st.markdown("### Latest V2X Event")
e1, e2, e3, e4 = st.columns(4)
e1.metric("Receiver",   str(row.vehicle_rx))
e2.metric("Sender",     str(row.vehicle_tx))
e3.metric("Distance",   f"{float(row.distance_m):.2f} m")
e4.metric("Risk Level", risk)

st.markdown(
    f"<div style='background:{dec_bg};padding:13px 18px;border-radius:6px;"
    f"margin-top:8px;border-left:4px solid {color}'>"
    f"<span style='color:#aaa'>Decision: </span>"
    f"<strong style='color:#fff;font-size:1.1em'>{dec_lbl}</strong>"
    f"</div>",
    unsafe_allow_html=True,
)
st.divider()

# ── V2X EVENT HISTORY ─────────────────────────────────────────────────────────
st.markdown("### V2X Event History")
st.dataframe(log_df, height=280, hide_index=True, width="stretch")
st.divider()

# ── RISK SUMMARY ──────────────────────────────────────────────────────────────
st.markdown("### Risk Summary")
risk_counts = df["risk"].value_counts().reset_index()
risk_counts.columns = ["Risk", "Count"]
bar_risk = (
    alt.Chart(risk_counts)
    .mark_bar()
    .encode(
        x=alt.X("Risk:N", axis=alt.Axis(labelAngle=0, labelFontSize=13)),
        y=alt.Y("Count:Q", title="Number of Frames"),
        color=alt.Color(
            "Risk:N",
            scale=alt.Scale(
                domain=["CRITICAL", "WARNING", "NORMAL"],
                range=["#e74c3c", "#f39c12", "#2ecc71"],
            ),
            legend=None,
        ),
        tooltip=["Risk:N", "Count:Q"],
    )
    .properties(height=280)
)
st.altair_chart(bar_risk, use_container_width=True)
st.divider()

# ── VEHICLE DECISION SUMMARY ──────────────────────────────────────────────────
st.markdown("### Vehicle Decision Summary")
dec_summary = df["decision"].value_counts().reset_index()
dec_summary.columns = ["Decision", "Number of Events"]
st.dataframe(dec_summary, hide_index=True, width="stretch")
