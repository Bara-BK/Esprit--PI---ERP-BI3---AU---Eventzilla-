#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════════════╗
║   Power BI Performance Analyzer — Audit Script                      ║
║   Usage: python pbi_audit.py <path_to_performance_json>             ║
║   Reads the JSON exported from Power BI Performance Analyzer        ║
║   and produces a full performance audit with recommendations.       ║
╚══════════════════════════════════════════════════════════════════════╝
"""

import json
import sys
import os
import os
from datetime import datetime, timezone
from collections import defaultdict

# ─────────────────────────────────────────────────────────────────────────────
# THRESHOLDS (ms) — adjust to match your performance SLA targets
# ─────────────────────────────────────────────────────────────────────────────
THRESHOLDS = {
    "visual_total_ok":       500,   # total visual load ≤ 500ms → OK
    "visual_total_warn":     800,   # 500–800ms → WARNING
                                    # > 800ms → CRITICAL
    "dax_fast":              100,   # ≤ 100ms → fast
    "dax_ok":                300,   # 100–300ms → acceptable
    "dax_slow":              600,   # 300–600ms → slow
                                    # > 600ms → very slow
    "render_ok":             200,   # ≤ 200ms render → OK
    "render_warn":           400,   # 200–400ms → WARNING
    "page_load_ok":          1000,  # total page refresh ≤ 1s → OK
    "page_load_warn":        3000,  # 1–3s → acceptable
                                    # > 3s → critical
    "query_count_warn":      10,    # > 10 queries per page → review
    "query_count_critical":  20,    # > 20 → optimize
}

COLORS = {
    "ok":       "\033[92m",   # green
    "warn":     "\033[93m",   # yellow
    "critical": "\033[91m",   # red
    "info":     "\033[94m",   # blue
    "bold":     "\033[1m",
    "dim":      "\033[2m",
    "reset":    "\033[0m",
    "header":   "\033[95m",   # magenta
    "cyan":     "\033[96m",
}

def c(color_key, text):
    """Wrap text in ANSI color codes."""
    return f"{COLORS.get(color_key, '')}{text}{COLORS['reset']}"

def status_label(ms, ok_thresh, warn_thresh):
    if ms <= ok_thresh:
        return c("ok", "✓ OK")
    elif ms <= warn_thresh:
        return c("warn", "⚠ WARNING")
    else:
        return c("critical", "✗ CRITICAL")

# ─────────────────────────────────────────────────────────────────────────────
# DATA LOADING
# ─────────────────────────────────────────────────────────────────────────────
def load_json(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except FileNotFoundError:
        print(c("critical", f"[ERROR] File not found: {path}"))
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(c("critical", f"[ERROR] Invalid JSON: {e}"))
        sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def parse_iso(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))

def duration_ms(event):
    if "start" in event and "end" in event:
        return (parse_iso(event["end"]) - parse_iso(event["start"])).total_seconds() * 1000
    return None

def bar(value, max_val, width=30, ok=500, warn=800):
    filled = int((value / max(max_val, 1)) * width)
    if value <= ok:
        color = "ok"
    elif value <= warn:
        color = "warn"
    else:
        color = "critical"
    return c(color, "█" * filled) + c("dim", "░" * (width - filled)) + f" {value:.0f}ms"

def separator(char="─", width=72):
    return c("dim", char * width)

def section_header(title, char="═"):
    pad = (72 - len(title) - 4) // 2
    return (
        "\n" + c("header", char * 72) + "\n" +
        c("header", char * pad + "  " + title + "  " + char * (72 - pad - len(title) - 4)) + "\n" +
        c("header", char * 72)
    )

# ─────────────────────────────────────────────────────────────────────────────
# ANALYSIS FUNCTIONS
# ─────────────────────────────────────────────────────────────────────────────
def analyze_visuals(events):
    """Extract and analyze Visual Container Lifecycle events."""
    visuals = [
        e for e in events
        if e["name"] == "Visual Container Lifecycle" and "metrics" in e
    ]
    result = []
    for v in visuals:
        dur = duration_ms(v)
        m = v["metrics"]
        result.append({
            "id":           m.get("visualId", "?"),
            "title":        m.get("visualTitle", "Untitled"),
            "type":         m.get("visualType", "unknown"),
            "duration_ms":  dur,
            "initial_load": m.get("initialLoad", False),
            "status":       m.get("status"),
        })
    result.sort(key=lambda x: x["duration_ms"] or 0, reverse=True)
    return result

def analyze_dax(events):
    """Extract Execute DAX Query events with full query text."""
    dax_events = [e for e in events if e["name"] == "Execute DAX Query"]
    result = []
    for e in dax_events:
        dur = duration_ms(e)
        m = e.get("metrics", {})
        query_text = m.get("QueryText", "")
        row_count = m.get("RowCount", None)

        # Extract tables referenced (lines containing 'public ')
        tables = sorted(set(
            part.strip().strip("'")
            for line in query_text.splitlines()
            for part in line.split()
            if part.strip("'").startswith("public ")
        ))

        # Detect query patterns
        patterns = []
        if "SUMMARIZECOLUMNS" in query_text:    patterns.append("SUMMARIZECOLUMNS")
        if "CALCULATETABLE" in query_text:      patterns.append("CALCULATETABLE")
        if "CALCULATE(" in query_text:          patterns.append("CALCULATE")
        if "NATURALINNERJOIN" in query_text or "NATURALLEFTOUTERJOIN" in query_text:
            patterns.append("JOIN")
        if "TOPN(" in query_text:               patterns.append("TOPN")
        if "SAMPLE(" in query_text:             patterns.append("SAMPLE")
        if "FILTER(" in query_text:             patterns.append("FILTER")
        if "LocalDateTable" in query_text:      patterns.append("⚠ LocalDateTable")
        if "DATE(" in query_text:
            import re
            hardcoded = re.findall(r"DATE\(\d{4},\s*\d+,\s*\d+\)", query_text)
            if hardcoded:
                patterns.append(f"⚠ HardcodedDate({hardcoded[0]})")

        result.append({
            "duration_ms":  dur,
            "row_count":    row_count,
            "tables":       tables,
            "patterns":     patterns,
            "parent_id":    e.get("parentId", ""),
            "query_text":   query_text,
        })
    result.sort(key=lambda x: x["duration_ms"] or 0, reverse=True)
    return result

def analyze_renders(events):
    """Extract Render events."""
    renders = [e for e in events if e["name"] == "Render"]
    result = []
    for r in renders:
        dur = duration_ms(r)
        result.append({"duration_ms": dur, "parent_id": r.get("parentId", "")})
    result.sort(key=lambda x: x["duration_ms"] or 0, reverse=True)
    return result

def analyze_page_load(events):
    """Measure total page refresh time from UserAction_Refresh to last event end."""
    refresh_start = None
    last_end = None
    for e in events:
        if e.get("metrics", {}).get("sourceLabel") == "UserAction_Refresh":
            refresh_start = parse_iso(e["start"])
        if "end" in e:
            end = parse_iso(e["end"])
            if last_end is None or end > last_end:
                last_end = end
    if refresh_start and last_end:
        return (last_end - refresh_start).total_seconds() * 1000
    return None

def analyze_query_types(events):
    """Count all event types."""
    counts = defaultdict(int)
    for e in events:
        counts[e["name"]] += 1
    return dict(sorted(counts.items(), key=lambda x: -x[1]))

# ─────────────────────────────────────────────────────────────────────────────
# RECOMMENDATION ENGINE
# ─────────────────────────────────────────────────────────────────────────────
def generate_recommendations(visuals, dax_queries, renders, page_load_ms, event_counts):
    recs = []
    score_penalties = 0  # track issue severity

    # ── Visual Count ──────────────────────────────────────────────────────────
    n_visuals = len(visuals)
    if n_visuals > 15:
        recs.append({
            "severity": "warning",
            "category": "Visual Density",
            "issue": f"Page contains {n_visuals} visuals — high density for a single refresh.",
            "recommendation": "Consider splitting into sub-pages or using drill-through to reduce per-page visual count below 10–12."
        })
        score_penalties += 1

    # ── Slow Visuals ──────────────────────────────────────────────────────────
    critical_visuals = [v for v in visuals if (v["duration_ms"] or 0) > THRESHOLDS["visual_total_warn"]]
    warn_visuals = [v for v in visuals if THRESHOLDS["visual_total_ok"] < (v["duration_ms"] or 0) <= THRESHOLDS["visual_total_warn"]]

    for v in critical_visuals:
        recs.append({
            "severity": "critical",
            "category": "Slow Visual",
            "issue": f"'{v['title']}' ({v['type']}) loaded in {v['duration_ms']:.0f}ms — exceeds {THRESHOLDS['visual_total_warn']}ms threshold.",
            "recommendation": f"Investigate query and render breakdown for this visual. Consider pre-aggregating data or simplifying the measure logic."
        })
        score_penalties += 2

    if warn_visuals:
        types_in_warn = list(set(v["type"] for v in warn_visuals))
        recs.append({
            "severity": "warning",
            "category": "Visual Load Time",
            "issue": f"{len(warn_visuals)} visuals in the 500–800ms warning zone: {', '.join(types_in_warn)}.",
            "recommendation": "These are acceptable today but will degrade as data volume grows. Monitor them over time and consider optimization before row counts increase significantly."
        })
        score_penalties += 1

    # ── Card KPI Query Isolation ──────────────────────────────────────────────
    card_visuals = [v for v in visuals if v["type"] == "cardVisual"]
    if len(card_visuals) >= 3:
        recs.append({
            "severity": "warning",
            "category": "KPI Card Query Pattern",
            "issue": f"Found {len(card_visuals)} card visuals, each firing its own separate DAX query ({len(card_visuals)} queries for {len(card_visuals)} cards).",
            "recommendation": (
                "Consolidate related KPI measures into a single multi-row card visual, "
                "or create a summary calculated table that all cards read from — reducing N queries to 1. "
                "This is especially impactful when card measures share the same filter context."
            )
        })
        score_penalties += 1

    # ── DAX Query Count ───────────────────────────────────────────────────────
    n_dax = len(dax_queries)
    if n_dax > THRESHOLDS["query_count_critical"]:
        recs.append({
            "severity": "critical",
            "category": "Query Count",
            "issue": f"{n_dax} DAX queries fired on this page — exceeds the critical threshold of {THRESHOLDS['query_count_critical']}.",
            "recommendation": "Reduce visual count, consolidate measures, or use report-level filters to share query results across visuals."
        })
        score_penalties += 2
    elif n_dax > THRESHOLDS["query_count_warn"]:
        recs.append({
            "severity": "warning",
            "category": "Query Count",
            "issue": f"{n_dax} DAX queries per page refresh — above the {THRESHOLDS['query_count_warn']} warning threshold.",
            "recommendation": "Consider consolidating visuals or using shared filter context."
        })
        score_penalties += 1

    # ── Slow DAX Queries ──────────────────────────────────────────────────────
    for i, q in enumerate(dax_queries):
        ms = q["duration_ms"] or 0
        if ms > THRESHOLDS["dax_slow"]:
            issues = []
            if "JOIN" in q["patterns"]:
                issues.append("uses a cross-table JOIN pattern which is expensive at scale")
            if q.get("row_count", 0) and q["row_count"] > 50:
                issues.append(f"returns {q['row_count']} rows — consider pre-aggregating")
            if "⚠ LocalDateTable" in q["patterns"]:
                issues.append("references auto-generated LocalDateTable instead of dim_date")
            issue_str = "; ".join(issues) if issues else "complex query structure"
            recs.append({
                "severity": "critical",
                "category": "Slow DAX Query",
                "issue": f"Query #{i+1} took {ms:.0f}ms ({issue_str}). Tables: {', '.join(q['tables'][:3]) if q['tables'] else 'unknown'}.",
                "recommendation": (
                    "Profile this query in DAX Studio to identify the bottleneck. "
                    "If it involves NATURALINNERJOIN or NATURALLEFTOUTERJOIN, pre-compute the cross-product "
                    "as a calculated table in the model. Ensure related tables have proper relationships."
                )
            })
            score_penalties += 2

    # ── LocalDateTable Usage ──────────────────────────────────────────────────
    local_date_queries = [q for q in dax_queries if "⚠ LocalDateTable" in q["patterns"]]
    if local_date_queries:
        recs.append({
            "severity": "warning",
            "category": "Auto Date/Time Tables",
            "issue": f"{len(local_date_queries)} DAX queries reference auto-generated 'LocalDateTable' instead of your model's date dimension.",
            "recommendation": (
                "Go to File → Options → Data Load → uncheck 'Auto date/time for new files'. "
                "Then mark your 'public dim_date' table as a Date Table (Table Tools → Mark as Date Table). "
                "This eliminates LocalDateTable overhead and improves DAX time-intelligence performance."
            )
        })
        score_penalties += 1

    # ── Hardcoded Dates ───────────────────────────────────────────────────────
    hardcoded_date_queries = [q for q in dax_queries if any("HardcodedDate" in p for p in q["patterns"])]
    if hardcoded_date_queries:
        dates = []
        for q in hardcoded_date_queries:
            for p in q["patterns"]:
                if "HardcodedDate" in p:
                    dates.append(p)
        recs.append({
            "severity": "warning",
            "category": "Hardcoded Date Filter",
            "issue": f"Detected hardcoded DATE() values in {len(hardcoded_date_queries)} queries: {'; '.join(set(dates))}.",
            "recommendation": (
                "Verify that these dates reflect the active slicer context and are not stale. "
                "If measures use fixed DATE() values instead of LASTDATE() or MAX(dim_date[full_date]), "
                "slicers will not correctly propagate to those visuals. "
                "Replace with dynamic context references such as MAX('public dim_date'[full_date])."
            )
        })
        score_penalties += 1

    # ── Map Visual ────────────────────────────────────────────────────────────
    map_visuals = [v for v in visuals if "map" in v["type"].lower() or "Map" in v["title"]]
    if map_visuals:
        recs.append({
            "severity": "info",
            "category": "Geographic Visual",
            "issue": f"Detected {len(map_visuals)} map visual(s): {', '.join(v['title'] for v in map_visuals)}.",
            "recommendation": (
                "Azure Map / filled map visuals are inherently resource-heavy and depend on external tile loading. "
                "If the map DAX query returns > 50 rows, pre-aggregate revenue/metrics by city in a calculated table. "
                "Remove secondary measures from map tooltips that are not spatially relevant."
            )
        })

    # ── Render Times ──────────────────────────────────────────────────────────
    slow_renders = [r for r in renders if (r["duration_ms"] or 0) > THRESHOLDS["render_warn"]]
    if slow_renders:
        recs.append({
            "severity": "warning",
            "category": "Render Performance",
            "issue": f"{len(slow_renders)} visual(s) have render time > {THRESHOLDS['render_warn']}ms (max: {max(r['duration_ms'] for r in slow_renders):.0f}ms).",
            "recommendation": (
                "High render times indicate complex SVG/canvas drawing. Check for visuals with many data points, "
                "custom visuals from AppSource, or overlapping chart layers. Consider enabling 'Reduce visual rendering' "
                "for high-point-count charts, or switch to server-side rendered visuals."
            )
        })
        score_penalties += 1

    # ── Page Load ─────────────────────────────────────────────────────────────
    if page_load_ms:
        if page_load_ms > THRESHOLDS["page_load_warn"]:
            recs.append({
                "severity": "critical",
                "category": "Page Load Time",
                "issue": f"Total page refresh time is {page_load_ms:.0f}ms — exceeds the {THRESHOLDS['page_load_warn']}ms threshold.",
                "recommendation": "Implement incremental refresh, reduce visual density, and optimize the slowest DAX queries first."
            })
            score_penalties += 3
        elif page_load_ms > THRESHOLDS["page_load_ok"]:
            recs.append({
                "severity": "warning",
                "category": "Page Load Time",
                "issue": f"Total page refresh time is {page_load_ms:.0f}ms — above the 1-second optimal threshold.",
                "recommendation": "Within acceptable range, but aim to reduce below 1 second by consolidating KPI queries and optimizing slow visuals."
            })
            score_penalties += 1

    # ── Slicer Count ──────────────────────────────────────────────────────────
    slicers = [v for v in visuals if v["type"] == "slicer"]
    if len(slicers) >= 3:
        recs.append({
            "severity": "info",
            "category": "Slicer Overhead",
            "issue": f"{len(slicers)} slicer(s) detected. Each fires its own query to populate dropdown values.",
            "recommendation": (
                "Ensure slicer columns (service_type, city, etc.) are indexed in the database. "
                "If slicers are used across multiple pages, consider using report-level slicers or sync slicers "
                "rather than duplicating them page-by-page."
            )
        })

    # ── Overall Score ─────────────────────────────────────────────────────────
    if score_penalties == 0:
        overall = ("A — Excellent", "ok")
    elif score_penalties <= 2:
        overall = ("B — Good", "ok")
    elif score_penalties <= 5:
        overall = ("C — Needs Improvement", "warn")
    else:
        overall = ("D — Poor Performance", "critical")

    return recs, overall, score_penalties

# ─────────────────────────────────────────────────────────────────────────────
# REPORT PRINTING
# ─────────────────────────────────────────────────────────────────────────────
def print_report(path, data):
    events = data.get("events", [])
    session = data.get("sessionId", "N/A")
    version = data.get("version", "N/A")

    visuals      = analyze_visuals(events)
    dax_queries  = analyze_dax(events)
    renders      = analyze_renders(events)
    page_load_ms = analyze_page_load(events)
    event_counts = analyze_query_types(events)

    recs, overall, score_penalties = generate_recommendations(
        visuals, dax_queries, renders, page_load_ms, event_counts
    )

    # ── HEADER ────────────────────────────────────────────────────────────────
    print("\n" + c("bold", "╔" + "═" * 70 + "╗"))
    print(c("bold", "║") + c("header", "   POWER BI PERFORMANCE AUDIT".center(70)) + c("bold", "║"))
    print(c("bold", "║") + c("dim", "   Automated analysis from Performance Analyzer JSON export".center(70)) + c("bold", "║"))
    print(c("bold", "╚" + "═" * 70 + "╝"))
    print(f"  {c('dim', 'File:')}     {path}")
    print(f"  {c('dim', 'Session:')}  {session}")
    print(f"  {c('dim', 'Version:')}  {version}")
    print(f"  {c('dim', 'Events:')}   {len(events)}")
    print(f"  {c('dim', 'Analyzed:')} {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

    # ── OVERALL STATUS ────────────────────────────────────────────────────────
    print(section_header("OVERALL STATUS"))
    grade_text, grade_color = overall
    print(f"\n  {c('bold', 'Grade:')}  {c(grade_color, grade_text)}")
    if page_load_ms:
        print(f"  {c('bold', 'Page Load:')}  {c('info', f'{page_load_ms:.0f} ms')}  {status_label(page_load_ms, THRESHOLDS['page_load_ok'], THRESHOLDS['page_load_warn'])}")
    print(f"  {c('bold', 'Total Visuals:')}  {len(visuals)}")
    print(f"  {c('bold', 'Total DAX Queries:')}  {len(dax_queries)}")
    print(f"  {c('bold', 'Issues Found:')}  {score_penalties} penalty point(s)")
    print(f"  {c('bold', 'Recommendations:')}  {len(recs)}")

    # ── EVENT BREAKDOWN ───────────────────────────────────────────────────────
    print(section_header("EVENT BREAKDOWN"))
    print()
    for etype, count in event_counts.items():
        bar_w = min(count * 2, 40)
        print(f"  {etype:<35} {c('cyan', '▪' * bar_w)} {count}")

    # ── VISUAL LOAD TIMES ─────────────────────────────────────────────────────
    print(section_header("VISUAL LOAD TIMES (sorted slowest → fastest)"))
    print()
    max_dur = max((v["duration_ms"] or 0) for v in visuals) if visuals else 1
    for v in visuals:
        ms = v["duration_ms"] or 0
        status = status_label(ms, THRESHOLDS["visual_total_ok"], THRESHOLDS["visual_total_warn"])
        title_type = f"{v['title'][:30]:<30}  [{v['type'][:20]:<20}]"
        print(f"  {title_type}  {bar(ms, max_dur, width=25)}  {status}")

    # ── DAX QUERY ANALYSIS ────────────────────────────────────────────────────
    print(section_header("DAX QUERY ANALYSIS (sorted slowest → fastest)"))
    for i, q in enumerate(dax_queries):
        ms = q["duration_ms"] or 0
        status = status_label(ms, THRESHOLDS["dax_ok"], THRESHOLDS["dax_slow"])
        print()
        print(f"  {c('bold', f'Query #{i+1}')}  {c('info', f'{ms:.0f} ms')}  {status}  "
              f"rows={q['row_count'] if q['row_count'] is not None else '?'}")
        if q["tables"]:
            print(f"  {c('dim', 'Tables:')} {', '.join(q['tables'])}")
        if q["patterns"]:
            for p in q["patterns"]:
                color = "warn" if p.startswith("⚠") else "dim"
                print(f"  {c('dim', 'Pattern:')} {c(color, p)}")
        print(f"  {separator('·', 60)}")

    # ── RENDER TIME ANALYSIS ──────────────────────────────────────────────────
    print(section_header("RENDER TIME ANALYSIS"))
    print()
    if renders:
        max_r = max(r["duration_ms"] or 0 for r in renders)
        for r in renders[:10]:  # top 10
            ms = r["duration_ms"] or 0
            status = status_label(ms, THRESHOLDS["render_ok"], THRESHOLDS["render_warn"])
            print(f"  {bar(ms, max_r, width=30, ok=THRESHOLDS['render_ok'], warn=THRESHOLDS['render_warn'])}  {status}")

    # ── RECOMMENDATIONS ───────────────────────────────────────────────────────
    print(section_header("RECOMMENDATIONS"))
    print()

    severity_order = {"critical": 0, "warning": 1, "info": 2}
    recs_sorted = sorted(recs, key=lambda r: severity_order.get(r["severity"], 3))

    severity_icons = {
        "critical": c("critical", "✗ CRITICAL"),
        "warning":  c("warn",     "⚠ WARNING "),
        "info":     c("info",     "ℹ INFO    "),
    }

    for i, rec in enumerate(recs_sorted, 1):
        icon = severity_icons.get(rec["severity"], "  ")
        print(f"  [{i:02d}] {icon}  {c('bold', rec['category'])}")
        print(f"       {c('dim', 'Issue:')}  {rec['issue']}")
        print(f"       {c('ok', 'Fix:')}    {rec['recommendation']}")
        print(f"  {separator('·', 68)}")

    # ── THRESHOLDS REFERENCE ──────────────────────────────────────────────────
    print(section_header("THRESHOLDS REFERENCE (customize at top of script)"))
    print()
    print(f"  {'Metric':<35} {'OK':<12} {'WARNING':<12} {'CRITICAL'}")
    print(f"  {separator('─', 70)}")
    rows = [
        ("Visual total load",    f"≤ {THRESHOLDS['visual_total_ok']}ms",  f"≤ {THRESHOLDS['visual_total_warn']}ms",  f"> {THRESHOLDS['visual_total_warn']}ms"),
        ("DAX query duration",   f"≤ {THRESHOLDS['dax_ok']}ms",           f"≤ {THRESHOLDS['dax_slow']}ms",           f"> {THRESHOLDS['dax_slow']}ms"),
        ("Render duration",      f"≤ {THRESHOLDS['render_ok']}ms",        f"≤ {THRESHOLDS['render_warn']}ms",        f"> {THRESHOLDS['render_warn']}ms"),
        ("Page total load",      f"≤ {THRESHOLDS['page_load_ok']}ms",     f"≤ {THRESHOLDS['page_load_warn']}ms",     f"> {THRESHOLDS['page_load_warn']}ms"),
        ("DAX queries per page", f"≤ {THRESHOLDS['query_count_warn']}",   f"≤ {THRESHOLDS['query_count_critical']}", f"> {THRESHOLDS['query_count_critical']}"),
    ]
    for label, ok, warn, crit in rows:
        print(f"  {label:<35} {c('ok', ok):<22} {c('warn', warn):<22} {c('critical', crit)}")

    print("\n" + c("dim", "─" * 72))
    print(c("dim", "  End of audit. Generated by pbi_audit.py"))
    print(c("dim", "─" * 72) + "\n")



# ─────────────────────────────────────────────────────────────────────────────
# PDF EXPORT
# ─────────────────────────────────────────────────────────────────────────────
def export_pdf(out_path, path, data, visuals, dax_queries, renders, page_load_ms,
               event_counts, recs, overall, score_penalties):
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, HRFlowable, PageBreak
    )
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib import colors
    from reportlab.lib.units import mm

    NAVY  = colors.HexColor("#1F3864")
    BLUE  = colors.HexColor("#2E75B6")
    GREEN = colors.HexColor("#198239")
    AMBER = colors.HexColor("#E65100")
    RED   = colors.HexColor("#B71C1C")
    LIGHT = colors.HexColor("#EFF4FB")
    GRAY  = colors.HexColor("#666666")
    WHITE = colors.white
    LGREEN= colors.HexColor("#C6EFCE")
    LRED  = colors.HexColor("#FFC7CE")
    LYELLOW=colors.HexColor("#FFEB9C")

    styles = getSampleStyleSheet()
    def sty(name, **kw):
        return ParagraphStyle(name, parent=styles["Normal"], **kw)

    S_TITLE = sty("t",  fontSize=22, textColor=NAVY, spaceAfter=4,  fontName="Helvetica-Bold")
    S_SUB   = sty("s",  fontSize=11, textColor=BLUE, spaceAfter=12, fontName="Helvetica")
    S_H1    = sty("h1", fontSize=13, textColor=NAVY, spaceBefore=10,spaceAfter=4, fontName="Helvetica-Bold")
    S_BODY  = sty("b",  fontSize=9,  textColor=colors.black, spaceAfter=3, leading=13)
    S_SMALL = sty("sm", fontSize=8,  textColor=GRAY, spaceAfter=3, leading=11)
    S_CODE  = sty("co", fontSize=8,  fontName="Courier", textColor=NAVY, spaceAfter=2, leading=11)

    def hr():
        return HRFlowable(width="100%", thickness=1, color=BLUE, spaceAfter=5, spaceBefore=5)

    def section(txt):
        return [Spacer(1,4), Paragraph(txt, S_H1),
                HRFlowable(width="100%", thickness=2, color=BLUE, spaceAfter=5)]

    doc = SimpleDocTemplate(out_path, pagesize=A4,
        leftMargin=18*mm, rightMargin=18*mm,
        topMargin=18*mm, bottomMargin=18*mm)

    story = []

    # Title
    story += [
        Spacer(1, 15*mm),
        Paragraph("POWER BI PERFORMANCE AUDIT REPORT", S_TITLE),
        Paragraph("Automated analysis from Performance Analyzer JSON export", S_SUB),
        hr(),
        Paragraph(f"Source file: {os.path.basename(path)}", S_SMALL),
        Paragraph(f"Session: {data.get('sessionId','N/A')}  |  Version: {data.get('version','N/A')}", S_SMALL),
        Paragraph(f"Total events: {len(data.get('events',[]))}  |  Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}", S_SMALL),
        Spacer(1, 6*mm),
    ]

    # Overall Status
    story += section("OVERALL STATUS")
    grade_text, grade_color = overall
    gcolor = GREEN if grade_color == "ok" else AMBER if grade_color == "warn" else RED

    def sc(v, ok, warn):
        return GREEN if v <= ok else AMBER if v <= warn else RED

    sum_data = [
        ["Metric", "Value", "Status"],
        ["Overall Grade",       grade_text,                   ""],
        ["Page Load Time",      f"{page_load_ms:.0f} ms" if page_load_ms else "N/A",
                                "OK" if page_load_ms and page_load_ms<=THRESHOLDS["page_load_ok"] else "WARNING" if page_load_ms and page_load_ms<=THRESHOLDS["page_load_warn"] else "CRITICAL"],
        ["Total Visuals",       str(len(visuals)),             ""],
        ["Total DAX Queries",   str(len(dax_queries)),
                                "WARNING" if len(dax_queries)>THRESHOLDS["query_count_warn"] else "OK"],
        ["Penalty Points",      str(score_penalties),          ""],
        ["Recommendations",     str(len(recs)),                ""],
    ]

    sev_color_map = {"OK": GREEN, "WARNING": AMBER, "CRITICAL": RED}
    ts = TableStyle([
        ("BACKGROUND",  (0,0),(-1,0), NAVY),
        ("TEXTCOLOR",   (0,0),(-1,0), WHITE),
        ("FONTNAME",    (0,0),(-1,0), "Helvetica-Bold"),
        ("FONTSIZE",    (0,0),(-1,-1), 9),
        ("ROWBACKGROUNDS", (0,1),(-1,-1), [LIGHT, WHITE]),
        ("GRID",        (0,0),(-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0,0),(-1,-1), 4),
        ("BOTTOMPADDING",(0,0),(-1,-1), 4),
        ("LEFTPADDING", (0,0),(-1,-1), 8),
    ])
    for i, row in enumerate(sum_data[1:], 1):
        sc2 = sev_color_map.get(row[2])
        if sc2:
            ts.add("TEXTCOLOR", (2,i),(2,i), sc2)
            ts.add("FONTNAME",  (2,i),(2,i), "Helvetica-Bold")
    ts.add("TEXTCOLOR", (1,1),(1,1), gcolor)
    ts.add("FONTNAME",  (1,1),(1,1), "Helvetica-Bold")

    story.append(Table(sum_data, colWidths=[80*mm,60*mm,35*mm], style=ts))
    story.append(Spacer(1,4*mm))

    # Visual Load Times
    story += section("VISUAL LOAD TIMES (slowest → fastest)")
    vis_data = [["Visual Title", "Type", "Duration (ms)", "Status"]]
    for v in visuals:
        ms = v["duration_ms"] or 0
        st = "OK" if ms <= THRESHOLDS["visual_total_ok"] else "WARNING" if ms <= THRESHOLDS["visual_total_warn"] else "CRITICAL"
        vis_data.append([v["title"][:40], v["type"][:22], f"{ms:.0f}", st])

    vs = TableStyle([
        ("BACKGROUND",  (0,0),(-1,0), NAVY),
        ("TEXTCOLOR",   (0,0),(-1,0), WHITE),
        ("FONTNAME",    (0,0),(-1,0), "Helvetica-Bold"),
        ("FONTSIZE",    (0,0),(-1,-1), 8),
        ("ROWBACKGROUNDS", (0,1),(-1,-1), [LIGHT, WHITE]),
        ("GRID",        (0,0),(-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0,0),(-1,-1), 3),
        ("BOTTOMPADDING",(0,0),(-1,-1), 3),
        ("LEFTPADDING", (0,0),(-1,-1), 6),
    ])
    for i, row in enumerate(vis_data[1:], 1):
        sc2 = {"OK": LGREEN, "WARNING": LYELLOW, "CRITICAL": LRED}.get(row[3], WHITE)
        tc  = {"OK": GREEN,  "WARNING": AMBER,   "CRITICAL": RED}.get(row[3], colors.black)
        vs.add("BACKGROUND", (3,i),(3,i), sc2)
        vs.add("TEXTCOLOR",  (3,i),(3,i), tc)
        vs.add("FONTNAME",   (3,i),(3,i), "Helvetica-Bold")

    story.append(Table(vis_data, colWidths=[60*mm,40*mm,28*mm,28*mm], style=vs))
    story.append(Spacer(1,4*mm))

    # DAX Queries
    story += [PageBreak()]
    story += section("DAX QUERY ANALYSIS (slowest → fastest)")
    dax_data = [["#", "Duration", "Rows", "Tables (first 2)", "Flags"]]
    for i, q in enumerate(dax_queries, 1):
        ms = q["duration_ms"] or 0
        tables_str = ", ".join(q["tables"][:2]) if q["tables"] else "—"
        flags = [p for p in q["patterns"] if p.startswith("⚠")] or ["—"]
        dax_data.append([
            str(i),
            f"{ms:.0f} ms",
            str(q["row_count"]) if q["row_count"] is not None else "?",
            tables_str[:40],
            "; ".join(f[:30] for f in flags[:2]),
        ])

    ds = TableStyle([
        ("BACKGROUND",  (0,0),(-1,0), NAVY),
        ("TEXTCOLOR",   (0,0),(-1,0), WHITE),
        ("FONTNAME",    (0,0),(-1,0), "Helvetica-Bold"),
        ("FONTSIZE",    (0,0),(-1,-1), 8),
        ("ROWBACKGROUNDS", (0,1),(-1,-1), [LIGHT, WHITE]),
        ("GRID",        (0,0),(-1,-1), 0.5, colors.HexColor("#CCCCCC")),
        ("TOPPADDING",  (0,0),(-1,-1), 3),
        ("BOTTOMPADDING",(0,0),(-1,-1), 3),
        ("LEFTPADDING", (0,0),(-1,-1), 6),
    ])
    for i, row in enumerate(dax_data[1:], 1):
        ms = float(row[1].replace(" ms",""))
        if ms > THRESHOLDS["dax_slow"]:
            ds.add("BACKGROUND", (1,i),(1,i), LRED)
        elif ms > THRESHOLDS["dax_ok"]:
            ds.add("BACKGROUND", (1,i),(1,i), LYELLOW)
        else:
            ds.add("BACKGROUND", (1,i),(1,i), LGREEN)
        if "⚠" in row[4]:
            ds.add("TEXTCOLOR", (4,i),(4,i), AMBER)
            ds.add("FONTNAME",  (4,i),(4,i), "Helvetica-Bold")

    story.append(Table(dax_data, colWidths=[10*mm,22*mm,12*mm,60*mm,58*mm], style=ds))
    story.append(Spacer(1,4*mm))

    # Recommendations
    story += section("RECOMMENDATIONS")
    severity_order = {"critical": 0, "warning": 1, "info": 2}
    recs_sorted = sorted(recs, key=lambda r: severity_order.get(r["severity"], 3))
    sev_bg    = {"critical": colors.HexColor("#FFC7CE"), "warning": colors.HexColor("#FFEB9C"), "info": colors.HexColor("#DEEBFF")}
    sev_hdr   = {"critical": RED, "warning": AMBER, "info": BLUE}
    sev_label = {"critical": "CRITICAL", "warning": "WARNING", "info": "INFO"}

    for i, rec in enumerate(recs_sorted, 1):
        bg  = sev_bg.get(rec["severity"], WHITE)
        hdr = sev_hdr.get(rec["severity"], NAVY)
        lbl = sev_label.get(rec["severity"], "")
        rec_rows = [
            [Paragraph(f"[{i:02d}] {lbl} — {rec['category']}",
                       ParagraphStyle("rh", parent=styles["Normal"], fontSize=10, textColor=WHITE, fontName="Helvetica-Bold"))],
            [Paragraph(f"<b>Issue:</b> {rec['issue']}", S_BODY)],
        ]
        for line in rec["recommendation"].split("\n"):
            if line.strip():
                rec_rows.append([Paragraph(line.strip(), S_CODE if line.startswith("  ") else S_BODY)])

        rs = TableStyle([
            ("BACKGROUND",  (0,0),(-1,0), hdr),
            ("BACKGROUND",  (0,1),(-1,-1), bg),
            ("GRID",        (0,0),(-1,-1), 0.5, colors.HexColor("#CCCCCC")),
            ("TOPPADDING",  (0,0),(-1,-1), 5),
            ("BOTTOMPADDING",(0,0),(-1,-1), 5),
            ("LEFTPADDING", (0,0),(-1,-1), 8),
        ])
        story.append(Table(rec_rows, colWidths=[160*mm], style=rs))
        story.append(Spacer(1,3*mm))

    # Footer
    story += [hr(), Paragraph(
        f"Power BI Performance Audit  |  pbi_audit.py  |  {datetime.now().strftime('%Y-%m-%d')}",
        S_SMALL
    )]

    doc.build(story)
    print(f"  {c('ok','✓')} PDF exported → {out_path}")


# ─────────────────────────────────────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────
def main():
    if len(sys.argv) < 2:
        print(c("warn", "\nUsage: python pbi_audit.py <path_to_performance_json>\n"))
        print("  Example: python pbi_audit.py PowerBIPerformanceData.json")
        print()
        print("  How to export from Power BI Desktop:")
        print("  1. View → Performance Analyzer → Start Recording")
        print("  2. Refresh visuals (Ctrl+Alt+F5 or click \'Refresh visuals\')")
        print("  3. Click \'Export\' → Save as JSON")
        print("  4. Run this script on the exported file.")
        print()
        sys.exit(0)

    path = sys.argv[1]
    data = load_json(path)
    print_report(path, data)

    # ── PDF Export ────────────────────────────────────────────────────────────
    events       = data.get("events", [])
    visuals      = analyze_visuals(events)
    dax_queries  = analyze_dax(events)
    renders      = analyze_renders(events)
    page_load_ms = analyze_page_load(events)
    event_counts = analyze_query_types(events)
    recs, overall, score_penalties = generate_recommendations(
        visuals, dax_queries, renders, page_load_ms, event_counts
    )

    base    = os.path.splitext(os.path.basename(path))[0]
    out_dir = os.path.dirname(os.path.abspath(path))
    if not os.access(out_dir, os.W_OK):
        out_dir = os.getcwd()
    pdf_path = os.path.join(out_dir, base + "_audit_report.pdf")

    export_pdf(pdf_path, path, data, visuals, dax_queries, renders, page_load_ms,
               event_counts, recs, overall, score_penalties)


if __name__ == "__main__":
    main()
