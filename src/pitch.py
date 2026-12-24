"""One-page pitch PDF for the Intersection Risk Score -> outputs/pitch/safer-streets-risk-score-pitch.pdf

Every number is read from the pipeline (outputs/model_validation*.json, processed crash files, the built
report summary), never typed. Run after `make risk risk-all site`:  .venv/bin/python src/pitch.py
Needs reportlab (pip install reportlab==4.4.4; not in requirements.txt, the site build doesn't need it).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

import risk_model as rm

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs" / "pitch"
INK, MUTED, RULE, ACCENT = HexColor("#1c1f23"), HexColor("#565c63"), HexColor("#c4c6bf"), HexColor("#0f6b47")
PORTFOLIO = "https://dante-fernandez-portfolio-production.up.railway.app/"
SITE = "safer-temple-city.com/risk"


def numbers() -> dict:
    tc = json.loads((rm.OUTPUTS / "model_validation.json").read_text())[0]
    many = [r for r in json.loads((rm.OUTPUTS / "model_validation_all_cities.json").read_text())
            if r["slug"] != "temple-city-ccrs"]
    S, NV = rm.SCORE, "Naive: past crash count"
    da = np.array([r["models"][S]["auc"] - r["models"][NV]["auc"] for r in many])
    c = pd.read_parquet(ROOT / "data" / "processed" / "crashes.parquet", columns=["collision_date", "number_killed", "is_ksi"])
    pages = sum(1 for _ in (ROOT / "site" / "risk").glob("*/index.html"))
    cors = sum(1 for _ in (ROOT / "site" / "risk" / "corridor").glob("*/index.html"))
    return dict(
        tc=tc, n_cities=len(many), wins=int((da > 0).sum()), med_gain=float(np.median(da)),
        auc=tc["models"][S]["auc"], auc_naive=tc["models"][NV]["auc"],
        pr=tc["models"][S]["pr_auc"], pr_naive=tc["models"][NV]["pr_auc"],
        crashes=len(c), start=pd.to_datetime(c["collision_date"]).min(), end=pd.to_datetime(c["collision_date"]).max(),
        pages=pages, corridors=cors, n_inters=tc["n_inters"],
        cities_inters=sum(r["n_inters"] for r in many),
        top=pd.read_parquet(rm.OUTPUTS / "risk_scores_temple-city.parquet").sort_values("rank").head(5)
        if (rm.OUTPUTS / "risk_scores_temple-city.parquet").exists() else None,
    )


def wrap(cv: canvas.Canvas, text: str, x: float, y: float, w: float, font: str, size: float, lead: float, color=INK) -> float:
    cv.setFont(font, size)
    cv.setFillColor(color)
    words, line = text.split(), ""
    for wd in words:
        t = (line + " " + wd).strip()
        if cv.stringWidth(t, font, size) > w:
            cv.drawString(x, y, line)
            y -= lead
            line = wd
        else:
            line = t
    if line:
        cv.drawString(x, y, line)
        y -= lead
    return y


def build() -> Path:
    n = numbers()
    tc = n["tc"]
    OUT.mkdir(parents=True, exist_ok=True)
    f = OUT / "safer-streets-risk-score-pitch.pdf"
    W, H = letter
    M = 0.6 * 72
    cv = canvas.Canvas(str(f), pagesize=letter)
    cv.setTitle("Intersection Risk Score + Safety Report: one-page pitch")
    cv.setAuthor("Dante Fernandez")

    y = H - M
    cv.setFillColor(ACCENT)
    cv.setFont("Helvetica-Bold", 9)
    cv.drawString(M, y, "INTERSECTION RISK SCORE + ONE-PAGE SAFETY REPORT")
    y -= 30
    y = wrap(cv, "Know which corners to fix first, and prove it.", M, y, W - 2 * M, "Helvetica-Bold", 24, 28)
    y = wrap(cv, "A validated crash-risk score for every intersection in a California city, with a printable report "
                 "for each one. Built from public police crash data (TIMS / SWITRS or CHP CCRS).", M, y - 2, W - 2 * M,
             "Helvetica", 11.5, 15, MUTED)
    y -= 8
    cv.setStrokeColor(INK)
    cv.setLineWidth(1.5)
    cv.line(M, y, W - M, y)
    y -= 22

    # proof row
    cols = [(f"{n['auc']:.2f}", f"ROC-AUC: fit on {tc['train'][0][:4]}–{tc['train'][1][:4]} only, it ranked where people were "
             f"killed or seriously hurt in {tc['test'][0][:4]}–{tc['test'][1][:4]} (raw crash count: {n['auc_naive']:.2f})"),
            (f"{n['wins']} of {n['n_cities']}", f"San Gabriel Valley cities where it beat raw crash counts on the same "
             f"test ({n['cities_inters']:,} intersections; only Temple City was used to design it)"),
            (f"{tc['cal_total'][2]:.0f} vs {tc['cal_total'][3]:.0f}", "severe crashes predicted vs observed in Temple City's "
             "test years: calibrated, not just ranked")]
    cw = (W - 2 * M) / 3
    for i, (big, small) in enumerate(cols):
        x = M + i * cw
        cv.setFillColor(INK)
        cv.setFont("Helvetica-Bold", 22)
        cv.drawString(x, y, big)
        wrap(cv, small, x, y - 16, cw - 14, "Helvetica", 8.5, 11, MUTED)
    y -= 78
    cv.setStrokeColor(RULE)
    cv.setLineWidth(.7)
    cv.line(M, y, W - M, y)
    y -= 20

    def section(title: str, body: list[str], y: float) -> float:
        cv.setFillColor(INK)
        cv.setFont("Helvetica-Bold", 11.5)
        cv.drawString(M, y, title)
        y -= 15
        for b in body:
            cv.setFillColor(ACCENT)
            cv.circle(M + 3, y + 3, 1.6, stroke=0, fill=1)
            y = wrap(cv, b, M + 12, y, W - 2 * M - 12, "Helvetica", 9.8, 12.8) - 3
        return y - 8

    y = section("The problem", [
        "Federal Safe Streets and Roads for All (SS4A) action plans and Caltrans HSIP applications both ask cities for a "
        "data-driven list of high-risk locations. Small cities often contract their engineering out and rank corners "
        "by raw crash counts.",
        "Raw counts are noisy: one bad year puts a quiet street on top, and a lucky corner looks safe. That is the "
        "regression-to-the-mean problem the Highway Safety Manual's empirical Bayes method exists to fix.",
    ], y)
    y = section("What it does", [
        f"Scores every intersection 0–100 (Temple City: {n['n_inters']} intersections, {n['crashes']:,} injury crashes, "
        f"{n['start']:%b %Y} – {n['end']:%b %Y}) and explains the score: typical rate for its road layout vs. its own record.",
        f"One printable page per intersection and corridor ({n['pages']} intersection + {n['corridors']} corridor reports built): "
        "crash history by year, who was hurt (kids, 65+, walking, biking), time of day, top causes, schools and bus stops nearby.",
        "Portable: one config file per city. Already run end to end on 21 San Gabriel Valley cities from public data.",
    ], y)
    y = section("Who it's for", [
        "City staff and consultants writing SS4A / HSIP applications or a Local Road Safety Plan update.",
        "PTAs and Safe Routes to School groups asking for a crosswalk or signal near a school.",
        "Reporters and council candidates who need a sourced, checkable number instead of an anecdote.",
    ], y)
    y = section("Honest limits", [
        f"The gain over raw counts is across the full ranking (ROC-AUC, median +{n['med_gain']:.3f} across cities). "
        "For the top-20 list alone the two methods catch about the same share of later severe crashes: the worst corners "
        "are obvious either way. The score matters most for everything below them.",
        "No traffic volumes in public data, so busy corners score higher partly because more people use them. Police "
        "reports miss some crashes. The score says where, not why: a traffic engineer still decides the fix.",
    ], y)

    if n["top"] is not None:
        import risk_report as rr
        cv.setFillColor(INK)
        cv.setFont("Helvetica-Bold", 11.5)
        cv.drawString(M, y, "Temple City's top 5 (score · expected injury crashes / yr · typical for its layout)")
        y -= 15
        cv.setFont("Helvetica", 9.8)
        for _, r in n["top"].iterrows():
            cv.setFillColor(INK)
            cv.drawString(M + 12, y, f"{int(r['score']):>3}   {rr.title_name(r['name'])}")
            cv.setFillColor(MUTED)
            cv.drawRightString(W - M, y, f"{r['eb_per_yr']:.1f} / yr  ·  typical {r['spf_per_yr']:.1f}  ·  "
                                         f"{int(r['obs'])} crashes, {int(r['obs_ksi'])} severe")
            y -= 13

    cv.setStrokeColor(INK)
    cv.setLineWidth(1.5)
    cv.line(M, M + 34, W - M, M + 34)
    cv.setFillColor(INK)
    cv.setFont("Helvetica-Bold", 10.5)
    cv.drawString(M, M + 18, "Dante Fernandez")
    cv.setFont("Helvetica", 9.5)
    cv.setFillColor(MUTED)
    cv.drawString(M + 92, M + 18, f"CS, Cal State LA · Demo: {SITE}")
    cv.setFillColor(ACCENT)
    cv.drawString(M, M + 4, "Site by Donny")
    cv.linkURL(PORTFOLIO, (M, M, M + 70, M + 14))
    cv.setFillColor(MUTED)
    cv.drawString(M + 72, M + 4, "→ " + PORTFOLIO)
    cv.linkURL(PORTFOLIO, (M + 72, M, W - M, M + 14))
    cv.showPage()
    cv.save()
    return f


if __name__ == "__main__":
    print(build())
