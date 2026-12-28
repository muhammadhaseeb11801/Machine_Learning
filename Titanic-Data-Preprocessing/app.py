"""
Titanic Passenger Dashboard

Run:  python app.py   (or double-click run.bat)

Keep data.csv and dates.csv in the same folder as this file.
Only the Python standard library is used, so nothing needs to be installed.
"""

import csv
import json
import math
import os
import statistics
import subprocess
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
FILES = {"processed": "dates.csv", "source": "data.csv"}

# The files store Age min-max scaled to -1..1 and Parch scaled the same way.
# These are the original Titanic ranges, used to turn them back into real values.
AGE_MIN, AGE_MAX = 0.42, 80.0
PARCH_MAX = 6

PORTS = {"C": "Cherbourg", "Q": "Queenstown", "S": "Southampton"}


# ---------------------------------------------------------------- loading

def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def load(filename):
    path = os.path.join(HERE, filename)
    if not os.path.exists(path):
        return None
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        raw = list(reader)
        columns = reader.fieldnames or []

    ages = [to_float(r.get("Age")) for r in raw]
    known = [a for a in ages if a is not None]
    age_scaled = bool(known) and min(known) >= -1.001 and max(known) <= 1.001
    parch = [to_float(r.get("Parch")) for r in raw]
    parch_scaled = any(p is not None and p < 0 for p in parch)
    # A value equal to the column mean and repeated many times was a filled blank.
    mean_age = statistics.fmean(known) if known else None

    rows = []
    for r, age, p in zip(raw, ages, parch):
        filled = age is None or (mean_age is not None and abs(age - mean_age) < 1e-6)
        if age is not None and age_scaled:
            age = (age + 1) / 2 * (AGE_MAX - AGE_MIN) + AGE_MIN
        if p is not None and parch_scaled:
            p = (p + 1) / 2 * PARCH_MAX
        sex = str(r.get("Sex", "")).strip().lower()
        sex = {"0": "Female", "1": "Male", "female": "Female", "male": "Male"}.get(sex, "Unknown")
        rows.append({
            "id": r.get("PassengerId", ""),
            "name": r.get("Name", ""),
            "sex": sex,
            "survived": int(to_float(r.get("Survived")) or 0),
            "pclass": int(to_float(r.get("Pclass")) or 0),
            "age": None if age is None else round(age, 2),
            "age_filled": filled,
            "sibsp": int(to_float(r.get("SibSp")) or 0),
            "parch": 0 if p is None else int(round(p)),
            "fare": to_float(r.get("Fare")),
            "embarked": PORTS.get((r.get("Embarked") or "").strip(), "Not recorded"),
        })
    return {"rows": rows, "raw": raw, "columns": columns,
            "age_scaled": age_scaled, "parch_scaled": parch_scaled}


DATA = {key: load(name) for key, name in FILES.items()}


def dataset(key):
    return DATA.get(key) or DATA.get("processed") or DATA.get("source")


# ---------------------------------------------------------------- statistics

def quantile(ordered, q):
    """Linear interpolation, the same method pandas uses by default."""
    pos = (len(ordered) - 1) * q
    low, high = math.floor(pos), math.ceil(pos)
    return ordered[low] + (ordered[high] - ordered[low]) * (pos - low)


def box(label, values):
    v = sorted(values)
    if not v:
        return {"label": label, "n": 0}
    q1, median, q3 = (quantile(v, q) for q in (0.25, 0.5, 0.75))
    reach = 1.5 * (q3 - q1)
    inside = [x for x in v if q1 - reach <= x <= q3 + reach]
    return {"label": label, "n": len(v), "q1": q1, "median": median, "q3": q3,
            "low": min(inside), "high": max(inside),
            "outliers": [x for x in v if x < q1 - reach or x > q3 + reach]}


def density(values, grid):
    """Gaussian kernel density estimate (Silverman bandwidth)."""
    n = len(values)
    if n < 2:
        return []
    v = sorted(values)
    spread = min(statistics.stdev(v), (quantile(v, 0.75) - quantile(v, 0.25)) / 1.34)
    h = 0.9 * (spread or statistics.stdev(v) or 1) * n ** -0.2
    k = 1 / (n * h * math.sqrt(2 * math.pi))
    return [k * sum(math.exp(-0.5 * ((x - a) / h) ** 2) for a in v) for x in grid]


def group(rows, key, order):
    out = []
    for value, label in order:
        part = [r for r in rows if r[key] == value]
        alive = sum(r["survived"] for r in part)
        out.append({"label": label, "total": len(part), "survived": alive,
                    "died": len(part) - alive,
                    "rate": round(100 * alive / len(part), 1) if part else None})
    return out


def mean(values):
    return round(statistics.fmean(values), 1) if values else None


def build_stats(query):
    data = dataset(query.get("data", "processed"))
    rows = data["rows"]
    if query.get("sex"):
        rows = [r for r in rows if r["sex"] == query["sex"]]
    if query.get("pclass"):
        rows = [r for r in rows if str(r["pclass"]) == query["pclass"]]
    if query.get("port"):
        rows = [r for r in rows if r["embarked"] == query["port"]]
    if query.get("survived"):
        rows = [r for r in rows if str(r["survived"]) == query["survived"]]

    skip = query.get("skipfilled") == "1"
    aged = [r for r in rows if r["age"] is not None and not (skip and r["age_filled"])]
    ages = [r["age"] for r in aged]
    fares = [r["fare"] for r in rows if r["fare"] is not None]

    width = 5
    histogram = [{"from": lo, "to": lo + width,
                  "Male": sum(1 for r in aged if r["sex"] == "Male" and lo <= r["age"] < lo + width),
                  "Female": sum(1 for r in aged if r["sex"] == "Female" and lo <= r["age"] < lo + width),
                  "total": sum(1 for a in ages if lo <= a < lo + width)}
                 for lo in range(0, 85, width)]

    grid = [i * 1.0 for i in range(0, 86)]
    alive = sum(r["survived"] for r in rows)
    sexes = [("Female", "Female"), ("Male", "Male")]
    classes = [(1, "1st class"), (2, "2nd class"), (3, "3rd class")]

    gender_table = []
    for sex, label in sexes:
        part = [r for r in rows if r["sex"] == sex]
        s = group(rows, "sex", [(sex, label)])[0]
        s["age"] = mean([r["age"] for r in aged if r["sex"] == sex])
        s["fare"] = mean([r["fare"] for r in part if r["fare"] is not None])
        s["classes"] = [sum(1 for r in part if r["pclass"] == c) for c, _ in classes]
        gender_table.append(s)

    return {
        "total": len(rows), "all_total": len(data["rows"]), "survived": alive, "died": len(rows) - alive,
        "rate": round(100 * alive / len(rows), 1) if rows else None,
        "avg_age": mean(ages), "avg_fare": mean(fares),
        "age_used": len(ages),
        "age_filled": sum(1 for r in rows if r["age_filled"]),
        "by_sex": group(rows, "sex", sexes),
        "by_class": group(rows, "pclass", classes),
        "by_port": group(rows, "embarked", [(p, p) for p in list(PORTS.values()) + ["Not recorded"]
                                             if any(r["embarked"] == p for r in rows)]),
        "by_family": group([dict(r, fam=min(r["sibsp"] + r["parch"], 4)) for r in rows], "fam",
                           [(0, "Alone"), (1, "1"), (2, "2"), (3, "3"), (4, "4+")]),
        "gender_table": gender_table,
        "histogram": histogram,
        "density": {"x": grid,
                    "survived": density([r["age"] for r in aged if r["survived"]], grid),
                    "died": density([r["age"] for r in aged if not r["survived"]], grid)},
        "box_age": [box(lbl, [r["age"] for r in aged if r["sex"] == s]) for s, lbl in sexes],
        "box_fare": [box(lbl, [r["fare"] for r in rows if r["pclass"] == c and r["fare"] is not None])
                     for c, lbl in classes],
        "scatter": [[r["age"], r["fare"], r["sex"], r["survived"], r["name"]]
                    for r in aged if r["fare"] is not None],
        "rows": [[r["id"], r["name"], r["sex"], r["age"], r["pclass"], r["fare"],
                  r["embarked"], r["survived"], r["age_filled"]] for r in rows],
    }


def build_quality():
    """Compare data.csv with dates.csv, column by column."""
    out = {"files": [], "missing": [], "changes": [], "outliers": []}
    loaded = {FILES[k]: DATA[k] for k in ("source", "processed") if DATA[k]}
    for name, d in loaded.items():
        keys = [tuple(r.values()) for r in d["raw"]]
        out["files"].append({"name": name, "rows": len(d["raw"]), "columns": len(d["columns"]),
                             "duplicates": len(keys) - len(set(keys)),
                             "missing": sum(1 for r in d["raw"] for v in r.values() if not v)})
    first = dataset("processed")
    for col in first["columns"]:
        out["missing"].append([col] + [sum(1 for r in d["raw"] if not r.get(col)) for d in loaded.values()])
    if DATA["source"] and DATA["processed"]:
        after = {r["PassengerId"]: r for r in DATA["processed"]["raw"]}
        for r in DATA["source"]["raw"]:
            new = after.get(r["PassengerId"])
            if new:
                for col, value in r.items():
                    if new.get(col) != value:
                        out["changes"].append([r["PassengerId"], col, value or "(blank)", new.get(col)])
    rows = first["rows"]
    for label, key in (("Age", "age"), ("Fare", "fare"), ("SibSp", "sibsp"), ("Parch", "parch")):
        stats = box(label, [r[key] for r in rows if r[key] is not None])
        out["outliers"].append([label, len(stats.get("outliers", []))])
    out["age_scaled"] = first["age_scaled"]
    out["age_filled"] = sum(1 for r in rows if r["age_filled"])
    return out


# ---------------------------------------------------------------- page

PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Titanic Passenger Report</title>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font:14px/1.5 "Segoe UI",Arial,sans-serif;background:#f3f4f6;color:#1c2430}
.app{display:flex;min-height:100vh}
aside{width:224px;flex:none;background:#162536;color:#fff;position:sticky;top:0;height:100vh;display:flex;flex-direction:column}
.brand{padding:22px 22px 18px;border-bottom:1px solid #2b3c50}
.brand h1{font-size:17px;font-weight:600;line-height:1.3}
.brand p{font-size:12px;color:#9fb0c3;margin-top:4px}
nav{padding:12px 0}
nav button{display:block;width:100%;text-align:left;border:0;border-left:3px solid transparent;background:none;padding:11px 19px;font:inherit;color:#c3cfdc;cursor:pointer}
nav button:hover{background:#1e3044;color:#fff}
nav button.on{background:#23374d;border-left-color:#fff;color:#fff;font-weight:600}
.side-note{margin-top:auto;padding:16px 22px;border-top:1px solid #2b3c50;font-size:12px;color:#9fb0c3}
main{flex:1;min-width:0;padding:24px 28px 40px;max-width:1320px}
.top{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;margin-bottom:18px}
.top h2{font-size:22px;font-weight:600}
.top p{color:#667085;font-size:13px}
.filters{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;margin-bottom:16px}
#filters{background:#fff;border:1px solid #dde1e7;border-radius:6px;padding:12px 16px}
.filters label{font-size:12px;color:#667085;display:block;margin-bottom:3px}
select,input[type=search]{font:inherit;padding:6px 8px;border:1px solid #c9ced6;background:#fff;border-radius:4px;min-width:112px;display:block;color:#1c2430}
.filters .check{display:flex;gap:6px;align-items:center;font-size:13px;color:#1c2430;padding-bottom:7px;margin:0}
.btn{font:inherit;padding:6px 14px;border:1px solid #c9ced6;background:#fff;border-radius:4px;cursor:pointer;color:#1c2430}
.btn:hover{border-color:#162536}.btn:disabled{opacity:.45;cursor:default}
:focus-visible{outline:2px solid #2a78d6;outline-offset:1px}
.kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:12px;margin-bottom:16px}
.kpi{background:#fff;border:1px solid #dde1e7;border-radius:6px;padding:14px 16px}
.kpi span{display:block;font-size:12px;color:#667085}
.kpi b{display:block;font-size:26px;font-weight:600;line-height:1.3}
.kpi small{font-size:12px;color:#667085}
.findings{background:#fff;border:1px solid #dde1e7;border-left:4px solid #162536;border-radius:4px;padding:14px 18px;margin-bottom:16px}
.findings h3{font-size:14px;font-weight:600;margin-bottom:4px}
.findings ul{padding-left:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(400px,1fr));gap:16px}
.panel{background:#fff;border:1px solid #dde1e7;border-radius:6px;padding:16px 18px;min-width:0}
.panel.wide{grid-column:1/-1}
.panel h2{font-size:15px;font-weight:600}
.panel .sub{font-size:12.5px;color:#667085;margin-bottom:12px;padding-bottom:10px;border-bottom:1px solid #eceef2}
#scatter .sub{border:0;margin:0}
.legend{display:flex;gap:16px;font-size:12.5px;color:#475467;margin-bottom:6px;flex-wrap:wrap}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px}
svg{display:block;width:100%;height:auto}
svg text{font-size:12px;fill:#667085}
svg text.val{fill:#1c2430}
svg text.big{font-size:28px;font-weight:600;fill:#1c2430}
svg [data-tip]:not([fill=transparent]):hover{opacity:.82}
.page{display:none}.page.on{display:block}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #eceef2}
th{font-weight:600;background:#f7f8fa;color:#475467}
th.sort{cursor:pointer;white-space:nowrap}
tbody tr:hover td{background:#f7f9fc}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.scroll{overflow-x:auto}
.pager{display:flex;gap:10px;align-items:center;margin-top:12px}
#tip{position:fixed;display:none;background:#1c2430;color:#fff;padding:7px 10px;font-size:12.5px;border-radius:4px;pointer-events:none;white-space:pre;z-index:9}
.empty{color:#888;padding:30px 0;text-align:center}
@media(max-width:1150px){.kpis{grid-template-columns:repeat(3,1fr)}}
@media(max-width:760px){.app{display:block}aside{width:auto;height:auto;position:static}nav{display:flex;flex-wrap:wrap;padding:0}nav button{width:auto}.side-note{display:none}main{padding:12px}.grid{grid-template-columns:1fr}.kpis{grid-template-columns:repeat(2,1fr)}}
@media print{aside,#filters,#print,.pager{display:none!important}body{background:#fff}main{padding:0}.panel,.kpi,.findings{break-inside:avoid}*{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
</style>
</head>
<body>
<div class="app">
<aside>
<div class="brand"><h1>Titanic Passenger Report</h1><p>Survival analysis</p></div>
<nav id="nav">
  <button data-p="overview" class="on">Overview</button>
  <button data-p="gender">Male and Female</button>
  <button data-p="dist">Age and Fare</button>
  <button data-p="records">Passenger Records</button>
  <button data-p="quality">Data Preprocessing</button>
</nav>
<div class="side-note"><span id="records_n"></span><br>Source: data.csv and dates.csv</div>
</aside>
<main>
<div class="top"><div><h2 id="title">Overview</h2><p id="subtitle"></p></div><button class="btn" id="print">Print this page</button></div>
<div class="filters" id="filters">
  <div><label>Data file</label><select id="data"><option value="processed">Preprocessed (dates.csv)</option><option value="source">Before final step (data.csv)</option></select></div>
  <div><label>Gender</label><select id="sex"><option value="">All</option><option>Female</option><option>Male</option></select></div>
  <div><label>Ticket class</label><select id="pclass"><option value="">All</option><option value="1">1st</option><option value="2">2nd</option><option value="3">3rd</option></select></div>
  <div><label>Boarded at</label><select id="port"><option value="">All</option><option>Cherbourg</option><option>Queenstown</option><option>Southampton</option></select></div>
  <div><label>Outcome</label><select id="survived"><option value="">All</option><option value="1">Survived</option><option value="0">Did not survive</option></select></div>
  <label class="check"><input type="checkbox" id="skipfilled">Hide filled-in ages</label>
  <button class="btn" id="reset">Reset</button>
</div>

<div class="kpis" id="kpis"></div>

<section class="page on" id="overview"><div class="findings" id="findings"></div><div class="grid">
  <div class="panel"><h2>Gender split</h2><div class="sub">Share of passengers</div><div id="pieSex"></div></div>
  <div class="panel"><h2>Outcome</h2><div class="sub">Share of passengers who survived</div><div id="pieSurv"></div></div>
  <div class="panel"><h2>Survival by gender</h2><div class="sub">Number of passengers</div><div id="barSex"></div></div>
  <div class="panel"><h2>Survival by ticket class</h2><div class="sub">Number of passengers</div><div id="barClass"></div></div>
  <div class="panel"><h2>Survival by port</h2><div class="sub">Number of passengers</div><div id="barPort"></div></div>
  <div class="panel"><h2>Survival by family on board</h2><div class="sub">Siblings, spouse, parents and children travelling together</div><div id="barFam"></div></div>
</div></section>

<section class="page" id="gender"><div class="grid">
  <div class="panel wide"><h2>Male and female summary</h2><div class="sub">Follows the filters above</div><div class="scroll" id="genderTable"></div></div>
  <div class="panel"><h2>Survival rate by gender</h2><div class="sub">Percent of each group who survived</div><div id="rateSex"></div></div>
  <div class="panel"><h2>Age by gender</h2><div class="sub">Box: middle 50%. Line: median. Dots: outliers</div><div id="boxAge"></div></div>
  <div class="panel wide"><h2>Age histogram by gender</h2><div class="sub">Passengers in each 5-year band</div><div id="histSex"></div></div>
</div></section>

<section class="page" id="dist"><div class="grid">
  <div class="panel"><h2>Age histogram</h2><div class="sub">All selected passengers, 5-year bands</div><div id="hist"></div></div>
  <div class="panel"><h2>Age density</h2><div class="sub">Shape of the age spread for each outcome</div><div id="dens"></div></div>
  <div class="panel wide"><h2>Age and fare scatter plot</h2><div class="sub">One dot per passenger. Point at a dot to see the name</div>
    <div class="filters" style="margin:0 0 6px">
      <div><label>Colour by</label><select id="colorBy"><option value="surv">Outcome</option><option value="sex">Gender</option></select></div>
      <label class="check"><input type="checkbox" id="zoom">Zoom to fares up to 150</label>
    </div><div id="scatter"></div></div>
  <div class="panel wide"><h2>Fare by ticket class</h2><div class="sub">Box plot. Dots are fares far outside the usual range</div><div id="boxFare"></div></div>
</div></section>

<section class="page" id="records">
  <div class="panel">
    <div class="filters"><div><label>Search by name</label><input type="search" id="search" placeholder="Type a name"></div>
    <button class="btn" id="download">Download as CSV</button></div>
    <div class="scroll" id="table"></div>
    <div class="pager"><button class="btn" id="prev">Previous</button><span id="pageInfo"></span><button class="btn" id="next">Next</button></div>
  </div>
</section>

<section class="page" id="quality"><div class="grid" id="qualityBody"></div></section>
</main>
</div>
<div id="tip"></div>

<script>
const C={Male:"#2a78d6",Female:"#eb6834",Survived:"#1a9e6e",Died:"#a8324a",One:"#35597d"};
const INFO={overview:["Overview","Who was on board and who survived"],
  gender:["Male and Female","Side by side comparison by gender"],
  dist:["Age and Fare","How age and ticket price are spread"],
  records:["Passenger Records","Search, sort and download the passenger list"],
  quality:["Data Preprocessing","What differs between the two data files"]};
const $=id=>document.getElementById(id);
const esc=s=>String(s).replace(/[&<>"']/g,c=>"&#"+c.charCodeAt(0)+";");
const num=v=>v==null?"-":v.toLocaleString("en-US");
let S=null, pageNo=0, sortCol=0, sortDir=1, request=0;

const svg=(w,h,body)=>`<svg viewBox="0 0 ${w} ${h}" role="img">${body}</svg>`;
const txt=(x,y,t,a="middle",c="")=>`<text x="${x}" y="${y}" text-anchor="${a}" class="${c}">${esc(t)}</text>`;
const legend=items=>`<div class="legend">${items.map(([n,c])=>`<span><i style="background:${c}"></i>${n}</span>`).join("")}</div>`;
const empty='<div class="empty">No passengers match these filters</div>';

function niceMax(v){ if(v<=0) return 1; const p=Math.pow(10,Math.floor(Math.log10(v)));
  for(const m of [1,2,4,5,8,10]) if(m*p>=v) return m*p; return 10*p; }

function yAxis(max,l,r,t,b,w,h,fmt=v=>Math.round(v*100)/100){
  let o="";
  for(let i=0;i<=4;i++){const y=h-b-(h-t-b)*i/4;
    o+=`<line x1="${l}" x2="${w-r}" y1="${y}" y2="${y}" stroke="${i?"#e6e6e2":"#999"}"/>`+txt(l-6,y+4,fmt(max*i/4),"end");}
  return o;
}

function pie(id,parts){
  const total=parts.reduce((a,p)=>a+p[1],0);
  if(!total){$(id).innerHTML=empty;return;}
  let angle=-Math.PI/2, body="";
  const w=460,h=220,cx=115,cy=110,r=86;
  parts.forEach(([name,value,color],i)=>{
    const share=value/total, end=angle+share*2*Math.PI, tip=`${name}: ${value} (${(share*100).toFixed(1)}%)`;
    const arc=(a1,a2)=>`<path d="M${cx+r*Math.cos(a1)} ${cy+r*Math.sin(a1)}A${r} ${r} 0 ${a2-a1>Math.PI?1:0} 1 ${cx+r*Math.cos(a2)} ${cy+r*Math.sin(a2)}" fill="none" stroke="${color}" stroke-width="34" data-tip="${tip}"/>`;
    if(share>0.9999) body+=arc(angle,angle+Math.PI)+arc(angle+Math.PI,end);
    else if(share>0) body+=arc(angle,Math.max(angle,end-0.022));
    angle=end;
    const y=92+i*38;
    body+=`<rect x="245" y="${y-10}" width="11" height="11" rx="2" fill="${color}"/>`+txt(264,y,name,"start","val")+txt(455,y,`${num(value)}  |  ${(share*100).toFixed(1)}%`,"end","val");
  });
  body+=txt(cx,cy+5,num(total),"middle","big")+txt(cx,cy+24,"passengers");
  $(id).innerHTML=svg(w,h,body);
}

// Grouped vertical bars. series: [[name, key, colour]]
function bars(id,data,series,{w=460,h=240,suffix="",max=null,labels=true}={}){
  if(!data.some(d=>series.some(s=>d[s[1]]))){$(id).innerHTML=empty;return;}
  const l=40,r=8,t=18,b=28;
  max=max||niceMax(Math.max(...data.flatMap(d=>series.map(s=>d[s[1]]||0))));
  let body=yAxis(max,l,r,t,b,w,h);
  const slot=(w-l-r)/data.length, bw=Math.min(46,(slot-8)/series.length);
  data.forEach((d,i)=>{
    const start=l+slot*i+(slot-bw*series.length)/2;
    series.forEach(([name,key,color],j)=>{
      const v=d[key]; if(v==null) return;
      const bh=(h-t-b)*v/max, x=start+bw*j;
      const q=Math.min(4,bh,(bw-2)/2);
      if(bh>0) body+=`<path d="M${x+1} ${h-b}v${q-bh}q0 ${-q} ${q} ${-q}h${bw-2-2*q}q${q} 0 ${q} ${q}v${bh-q}z" fill="${color}" data-tip="${d.label} - ${name}: ${v}${suffix}"/>`;
      if(labels) body+=txt(x+bw/2,h-b-bh-5,v+suffix,"middle","val");
    });
    body+=txt(l+slot*i+slot/2,h-9,d.label);
  });
  $(id).innerHTML=(series.length>1?legend(series.map(s=>[s[0],s[2]])):"")+svg(w,h,body);
}

const outcomeSeries=[["Survived","survived",C.Survived],["Did not survive","died",C.Died]];

function histogram(id,bins,series,w){
  const data=bins.map(b=>({...b,label:String(b.from)}));
  bars(id,data,series.map(s=>[s[0],s[1],s[2]]),{w,h:250,labels:false});
  $(id).querySelectorAll("path[data-tip]").forEach(el=>{
    el.dataset.tip=el.dataset.tip.replace(/^(\d+)/,(m,a)=>`Age ${a} to ${+a+5}`);});
}

function densityPlot(id,d){
  const w=460,h=250,l=46,r=8,t=10,b=32;
  const all=d.survived.concat(d.died);
  if(!all.length){$(id).innerHTML=empty;return;}
  const max=niceMax(Math.max(...all)), X=v=>l+(w-l-r)*v/85, Y=v=>h-b-(h-t-b)*v/max;
  let body=yAxis(max,l,r,t,b,w,h,v=>v.toFixed(3));
  [["survived",C.Survived],["died",C.Died]].forEach(([k,c])=>{
    if(!d[k].length) return;
    const line=d[k].map((v,i)=>`${X(d.x[i])},${Y(v)}`).join(" ");
    body+=`<polygon points="${X(0)},${Y(0)} ${line} ${X(85)},${Y(0)}" fill="${c}" opacity=".12"/><polyline points="${line}" fill="none" stroke="${c}" stroke-width="2"/>`;
  });
  for(let a=0;a<=80;a+=10) body+=txt(X(a),h-16,a);
  body+=txt(w/2,h-4,"Age (years)");
  d.x.forEach((a,i)=>{const s=d.survived[i],x=d.died[i];
    body+=`<rect x="${X(a)-2}" y="${t}" width="${(w-l-r)/85}" height="${h-t-b}" fill="transparent" data-tip="Age ${a}\nSurvived: ${s==null?"-":s.toFixed(4)}\nDid not survive: ${x==null?"-":x.toFixed(4)}"/>`;});
  $(id).innerHTML=legend([["Survived",C.Survived],["Did not survive",C.Died]])+svg(w,h,body);
}

function boxPlot(id,boxes,colors,w,unit){
  const have=boxes.filter(b=>b.n);
  if(!have.length){$(id).innerHTML=empty;return;}
  const h=260,l=46,r=8,t=12,b=28;
  const max=niceMax(Math.max(...have.flatMap(x=>[x.high,...x.outliers]))), Y=v=>h-b-(h-t-b)*v/max;
  let body=yAxis(max,l,r,t,b,w,h);
  const slot=(w-l-r)/boxes.length;
  boxes.forEach((d,i)=>{
    const cx=l+slot*i+slot/2, c=colors[i], half=Math.min(45,slot/4);
    body+=txt(cx,h-9,`${d.label} (${d.n})`);
    if(!d.n) return;
    const tip=`${d.label}\nMedian: ${d.median.toFixed(1)} ${unit}\nMiddle 50%: ${d.q1.toFixed(1)} to ${d.q3.toFixed(1)}\nWhiskers: ${d.low.toFixed(1)} to ${d.high.toFixed(1)}\nOutliers: ${d.outliers.length}`;
    body+=`<path d="M${cx} ${Y(d.high)}V${Y(d.q3)}M${cx} ${Y(d.q1)}V${Y(d.low)}M${cx-half/2} ${Y(d.high)}h${half}M${cx-half/2} ${Y(d.low)}h${half}" stroke="#555" fill="none"/>`
      +`<rect x="${cx-half}" y="${Y(d.q3)}" width="${half*2}" height="${Math.max(1,Y(d.q1)-Y(d.q3))}" fill="${c}" data-tip="${tip}"/>`
      +`<line x1="${cx-half}" x2="${cx+half}" y1="${Y(d.median)}" y2="${Y(d.median)}" stroke="#fff" stroke-width="3"/>`;
    d.outliers.forEach(v=>body+=`<circle cx="${cx}" cy="${Y(v)}" r="3" fill="none" stroke="${c}" data-tip="${d.label}: ${v.toFixed(1)} ${unit}"/>`);
  });
  $(id).innerHTML=svg(w,h,body);
}

function scatter(){
  const by=$("colorBy").value, zoom=$("zoom").checked;
  const pts=S.scatter.filter(p=>!zoom||p[1]<=150);
  if(!pts.length){$("scatter").innerHTML=empty;return;}
  const w=1160,h=380,l=50,r=10,t=10,b=36;
  const max=niceMax(Math.max(...pts.map(p=>p[1]))), X=v=>l+(w-l-r)*v/85, Y=v=>h-b-(h-t-b)*v/max;
  let body=yAxis(max,l,r,t,b,w,h);
  for(let a=0;a<=80;a+=10) body+=txt(X(a),h-18,a);
  body+=txt(w/2,h-4,"Age (years). Vertical axis: fare");
  pts.forEach(([age,fare,sex,surv,name])=>{
    const c=by==="sex"?C[sex]||"#888":surv?C.Survived:C.Died;
    body+=`<circle cx="${X(age)}" cy="${Y(fare)}" r="4" fill="${c}" fill-opacity=".65" data-tip="${esc(name)}\nAge ${age}, fare ${fare}\n${sex}, ${surv?"survived":"did not survive"}"/>`;
  });
  const hidden=S.scatter.length-pts.length;
  $("scatter").innerHTML=legend(by==="sex"?[["Male",C.Male],["Female",C.Female]]:[["Survived",C.Survived],["Did not survive",C.Died]])
    +svg(w,h,body)+(hidden?`<div class="sub">${hidden} passengers with fares above 150 are not shown</div>`:"");
}

function genderTable(){
  const head=["Gender","Passengers","Survived","Did not survive","Survival rate","Average age","Average fare","1st class","2nd class","3rd class"];
  $("genderTable").innerHTML="<table><tr>"+head.map((x,i)=>`<th class="${i?"n":""}">${x}</th>`).join("")+"</tr>"+
    S.gender_table.map(g=>"<tr><td>"+g.label+"</td>"+[num(g.total),num(g.survived),num(g.died),g.rate==null?"-":g.rate+"%",num(g.age),num(g.fare),...g.classes.map(num)]
      .map(v=>`<td class="n">${v}</td>`).join("")+"</tr>").join("")+"</table>";
}

const COLS=[["ID",0,1],["Name",1],["Gender",2],["Age",3,1],["Class",4,1],["Fare",5,1],["Boarded at",6],["Outcome",7]];
function visibleRows(){
  const q=$("search").value.trim().toLowerCase();
  const rows=S.rows.filter(r=>r[1].toLowerCase().includes(q));
  const val=r=>sortCol===0?+r[0]:r[sortCol];
  return rows.sort((a,b)=>(val(a)>val(b)?1:val(a)<val(b)?-1:0)*sortDir);
}
function table(){
  const rows=visibleRows(), size=15, pages=Math.max(1,Math.ceil(rows.length/size));
  pageNo=Math.min(Math.max(pageNo,0),pages-1);
  $("table").innerHTML="<table><tr>"+COLS.map(([n,i,right])=>`<th class="sort ${right?"n":""}" data-col="${i}">${n}${sortCol===i?(sortDir>0?" &#9650;":" &#9660;"):""}</th>`).join("")+"</tr>"+
    rows.slice(pageNo*size,(pageNo+1)*size).map(r=>`<tr><td class="n">${esc(r[0])}</td><td>${esc(r[1])}</td><td>${r[2]}</td><td class="n">${r[3]==null?"-":r[3]+(r[8]?" (filled)":"")}</td><td class="n">${r[4]}</td><td class="n">${r[5]==null?"-":r[5].toFixed(2)}</td><td>${r[6]}</td><td>${r[7]?"Survived":"Did not survive"}</td></tr>`).join("")+"</table>";
  $("pageInfo").textContent=`${num(rows.length)} passengers, page ${pageNo+1} of ${pages}`;
  $("prev").disabled=pageNo===0; $("next").disabled=pageNo>=pages-1;
}

function findings(){
  const out=[], f=S.by_sex[0], m=S.by_sex[1], c1=S.by_class[0], c3=S.by_class[2];
  const filtered=$("survived").value!=="";
  if(!filtered&&f.total&&m.total) out.push(`Women survived at ${f.rate}% (${f.survived} of ${f.total}). Men survived at ${m.rate}% (${m.survived} of ${m.total}).`);
  if(!filtered&&c1.total&&c3.total) out.push(`1st class survival was ${c1.rate}%, compared with ${c3.rate}% in 3rd class.`);
  $("findings").style.display=out.length?"":"none";
  $("findings").innerHTML="<h3>Key findings</h3><ul>"+out.map(x=>`<li>${x}</li>`).join("")+"</ul>";
}

function render(){
  findings();
  const all=S.all_total;
  $("kpis").innerHTML=[["Passengers",num(S.total),all?`${(100*S.total/all).toFixed(0)}% of all records`:""],
    ["Survived",num(S.survived),"passengers"],["Did not survive",num(S.died),"passengers"],
    ["Survival rate",S.rate==null?"-":S.rate+"%","of selected"],["Average age",num(S.avg_age),"years"],["Average fare",num(S.avg_fare),"per passenger"]]
    .map(([k,v,n])=>`<div class="kpi"><span>${k}</span><b>${v}</b><small>${n}</small></div>`).join("");
  $("records_n").textContent=`${num(all)} passenger records`;
  const sx=Object.fromEntries(S.by_sex.map(x=>[x.label,x.total]));
  pie("pieSex",[["Male",sx.Male,C.Male],["Female",sx.Female,C.Female]]);
  pie("pieSurv",[["Survived",S.survived,C.Survived],["Did not survive",S.died,C.Died]]);
  bars("barSex",S.by_sex,outcomeSeries);
  bars("barClass",S.by_class,outcomeSeries);
  bars("barPort",S.by_port,outcomeSeries);
  bars("barFam",S.by_family,outcomeSeries);
  genderTable();
  bars("rateSex",S.by_sex,[["Survival rate","rate",C.One]],{suffix:"%",max:100,h:260});
  boxPlot("boxAge",S.box_age,[C.Female,C.Male],460,"years");
  histogram("histSex",S.histogram,[["Female","Female",C.Female],["Male","Male",C.Male]],1160);
  histogram("hist",S.histogram,[["Passengers","total",C.One]],460);
  densityPlot("dens",S.density);
  scatter();
  boxPlot("boxFare",S.box_fare,[C.One,C.One,C.One],1160,"fare");
  table();
}

const FILTERS=["data","sex","pclass","port","survived"];
async function refresh(){
  const mine=++request;
  const q=new URLSearchParams(FILTERS.map(f=>[f,$(f).value]));
  if($("skipfilled").checked) q.set("skipfilled","1");
  try{
    const data=await (await fetch("/api/stats?"+q)).json();
    if(mine!==request) return;
    S=data; pageNo=0; render();
  }catch(e){ $("kpis").innerHTML='<div class="kpi" style="grid-column:1/-1">Cannot reach the server. Start run.bat again.</div>'; }
}

async function quality(){
  const q=await (await fetch("/api/quality")).json();
  const t=(head,rows)=>"<div class='scroll'><table><tr>"+head.map(h=>`<th>${h}</th>`).join("")+"</tr>"+rows.map(r=>"<tr>"+r.map(v=>`<td>${esc(v)}</td>`).join("")+"</tr>").join("")+"</table></div>";
  const panel=(title,sub,body,wide)=>`<div class="panel ${wide?"wide":""}"><h2>${title}</h2><div class="sub">${sub}</div>${body}</div>`;
  $("qualityBody").innerHTML=
     panel("Files compared","Row, column, duplicate and blank counts",t(["File","Rows","Columns","Duplicate rows","Blank cells"],q.files.map(f=>[f.name,f.rows,f.columns,f.duplicates,f.missing])),true)
    +panel("Blank values by column","Before and after",t(["Column",...q.files.map(f=>f.name)],q.missing))
    +panel("Cells changed","Differences between data.csv and dates.csv",q.changes.length?t(["Passenger ID","Column","data.csv","dates.csv"],q.changes.slice(0,100)):"<p>No differences.</p>")
    +panel("Outliers (IQR method)","Values beyond 1.5 x IQR. They are kept in the data",t(["Column","Outliers"],q.outliers))
    +panel("Notes on the values","How to read this data",
      `<p>Sex is stored as 0 = female and 1 = male.</p><p>${q.age_scaled?"Age is stored scaled between -1 and 1. The dashboard converts it back to years using the range 0.42 to 80.":"Age is stored in years."}</p><p>${q.age_filled} passengers share the average age, which marks blanks that were filled with the mean.</p>`);
}

$("nav").onclick=e=>{const p=e.target.dataset.p; if(!p) return;
  [$("title").textContent,$("subtitle").textContent]=INFO[p]; scrollTo(0,0);
  document.querySelectorAll("nav button").forEach(b=>b.classList.toggle("on",b===e.target));
  document.querySelectorAll(".page").forEach(s=>s.classList.toggle("on",s.id===p));
  $("filters").style.display=$("kpis").style.display=p==="quality"?"none":"";
};
[...FILTERS,"skipfilled"].forEach(f=>$(f).onchange=refresh);
$("reset").onclick=()=>{FILTERS.slice(1).forEach(f=>$(f).value="");$("data").value="processed";$("skipfilled").checked=false;refresh();};
$("colorBy").onchange=$("zoom").onchange=scatter;
$("search").oninput=()=>{pageNo=0;table();};
$("prev").onclick=()=>{pageNo--;table();};
$("next").onclick=()=>{pageNo++;table();};
$("table").onclick=e=>{const c=e.target.dataset.col; if(c===undefined) return;
  sortDir=sortCol===+c?-sortDir:1; sortCol=+c; table();};
$("download").onclick=()=>{
  const cell=v=>`"${String(v??"").replace(/"/g,'""')}"`;
  const lines=[COLS.map(c=>c[0])].concat(visibleRows().map(r=>r.slice(0,8))).map(r=>r.map(cell).join(","));
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/csv"}));
  a.download="passengers.csv"; a.click();
};
document.addEventListener("mousemove",e=>{
  const tip=$("tip"), text=e.target.dataset&&e.target.dataset.tip;
  if(!text){tip.style.display="none";return;}
  tip.textContent=text; tip.style.display="block";
  tip.style.left=Math.min(e.clientX+12,innerWidth-tip.offsetWidth-8)+"px";
  tip.style.top=(e.clientY+14)+"px";
});
$("print").onclick=()=>print();
$("subtitle").textContent=INFO.overview[1];
refresh(); quality();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------- server

class Handler(BaseHTTPRequestHandler):
    def send(self, body, kind, code=200):
        payload = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            self.send(PAGE, "text/html")
        elif url.path == "/api/stats":
            self.send(json.dumps(build_stats(query)), "application/json")
        elif url.path == "/api/quality":
            self.send(json.dumps(build_quality()), "application/json")
        else:
            self.send("Not found", "text/plain", 404)

    def log_message(self, *args):
        pass  # keep the console window clean


def open_browser(url):
    """Open Google Chrome if it is installed, otherwise the default browser."""
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        chrome = os.path.join(os.environ.get(root, ""), "Google", "Chrome", "Application", "chrome.exe")
        if os.environ.get(root) and os.path.exists(chrome):
            subprocess.Popen([chrome, url])
            return
    webbrowser.open(url)


def main():
    if not any(DATA.values()):
        raise SystemExit("data.csv / dates.csv not found. Put them next to app.py:\n" + HERE)
    server = None
    for port in list(range(8050, 8060)) + [0]:
        try:
            # Windows lets two servers share a port, so switch address reuse off there.
            ThreadingHTTPServer.allow_reuse_address = os.name != "nt"
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    url = "http://127.0.0.1:%d" % server.server_address[1]
    print("Dashboard is running at", url)
    print("Keep this window open. Close it to stop the dashboard.")
    if not os.environ.get("NO_BROWSER"):
        threading.Timer(0.8, open_browser, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
