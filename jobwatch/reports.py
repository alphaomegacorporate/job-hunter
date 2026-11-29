"""Excel-friendly CSV and Unicode PDF reports."""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

FIELDS = ["type", "score", "match_pct", "cv_match_percent", "matched_track", "cv_match_reasons", "matched_skills", "cv_match_skills", "score_details", "lieu_principal", "zones_detectees", "adem_status", "adem_label", "relocation_status", "relocation_signals", "relocation_explicit", "freelance_signals", "seniority_warning", "source_category", "published_date", "published_age_hours", "freshness_bonus", "freshness_tag", "fast_track_label", "title", "company", "source", "published", "link", "contact_emails", "email_subject", "email_draft"]


def write_csv(jobs: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS, delimiter=";", extrasaction="ignore")
        writer.writeheader()
        writer.writerows(jobs)


def write_pdf(jobs: list[dict], path: Path) -> None:
    """Write the branded, dependency-free report consistently on every install."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_branded_pdf(jobs, path)


def _write_branded_pdf(jobs: list[dict], path: Path) -> None:
    """Self-contained, colored A4 PDF fallback with clickable offer links."""
    from collections import defaultdict

    pages: list[tuple[bytes, list[tuple[float, float, float, float, str]]]] = []
    stream = bytearray()
    links: list[tuple[float, float, float, float, str]] = []
    y = 0.0

    def rect(x: float, top: float, width: float, height: float, color: tuple[int, int, int]) -> None:
        r, g, b = (v / 255 for v in color)
        stream.extend(f"{r:.3f} {g:.3f} {b:.3f} rg {x} {842-top-height} {width} {height} re f\n".encode())

    def txt(text: str, x: float, top: float, size: int = 9, bold: bool = False, color=(35, 48, 58), url: str = "") -> None:
        encoded = text.encode("cp1252", "replace").decode("latin-1")
        safe = encoded.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        font = "F2" if bold else "F1"
        base = 842 - top - size
        r, g, b = (v / 255 for v in color)
        stream.extend(f"{r:.3f} {g:.3f} {b:.3f} rg BT /{font} {size} Tf {x:.1f} {base:.1f} Td ({safe}) Tj ET\n".encode("latin-1"))
        if url:
            width = min(500, max(30, len(encoded) * size * .48))
            links.append((42, base - 2, 42 + width, base + size + 2, url))

    def new_page() -> None:
        nonlocal stream, links, y
        if stream:
            pages.append((bytes(stream), links))
        stream, links = bytearray(), []
        rect(0, 0, 595, 90, (20, 44, 55))
        txt("JOB HUNTER  /  VEILLE INTERNATIONALE", 42, 24, 9, True, (160, 216, 188))
        txt("Opportunités à explorer", 42, 43, 21, True, (255, 255, 255))
        y = 112

    now = datetime.now().astimezone().strftime("%d/%m/%Y · %H:%M %Z")
    types = Counter(j.get("type", "") for j in jobs)
    lux = sum("Luxembourg" in str(j.get("zones_detectees", "")) for j in jobs)
    groups: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for job in jobs:
        groups[str(job.get("lieu_principal") or "Non précisé")][str(job.get("type") or "EMPLOI / CDI")].append(job)
    new_page()
    txt(f"Rapport du {now}", 42, y, 9, False, (95, 108, 116)); y += 24
    cards = [("TOTAL", len(jobs)), ("FREELANCE", types["FREELANCE"]), ("EMPLOI / CDI", types["EMPLOI / CDI"]), ("LUXEMBOURG", lux)]
    for i, (label, value) in enumerate(cards):
        x = 42 + i * 130
        rect(x, y, 120, 48, (239, 245, 241))
        txt(label, x + 9, y + 7, 7, True, (81, 103, 94))
        txt(str(value), x + 9, y + 21, 16, True, (26, 90, 62))
    y += 67
    for place, by_type in groups.items():
        if y > 715: new_page()
        rect(42, y, 511, 25, (229, 239, 233))
        txt(place.upper(), 52, y + 6, 11, True, (31, 80, 59)); y += 34
        for kind in ("FREELANCE", "EMPLOI / CDI"):
            if not by_type.get(kind): continue
            txt(kind, 44, y, 8, True, (89, 105, 99)); y += 16
            for job in by_type[kind]:
                if y > 730:
                    new_page()
                    rect(42, y, 511, 25, (229, 239, 233))
                    txt(f"{place.upper()} · SUITE", 52, y + 6, 11, True, (31, 80, 59)); y += 34
                    txt(kind, 44, y, 8, True, (89, 105, 99)); y += 16
                title = str(job.get("title") or "Offre sans titre")
                title = title if len(title) <= 88 else title[:85] + "…"
                rect(42, y - 2, 3, 100, (41, 132, 91))
                score = str(job.get("score", "0"))
                txt(f"{title}", 53, y, 10, True, (34, 46, 54))
                txt(f"SCORE {score}", 482, y, 8, True, (32, 114, 78))
                y += 15
                txt(f"Correspondance CV : {job.get('cv_match_percent', 0)}%", 53, y, 8, True, (32, 104, 147)); y += 12
                if job.get("fast_track_label"):
                    txt("FAST-TRACK (< 24h)", 53, y, 8, True, (136, 83, 0)); y += 12
                if job.get("freshness_tag"):
                    txt(f"Fraîcheur : {job.get('freshness_tag')}", 53, y, 8, False, (75, 91, 99)); y += 12
                if job.get("relocation_status"):
                    txt(f"Mobilité : {str(job.get('relocation_status'))[:75]}", 53, y, 8, False, (75, 91, 99)); y += 12
                if job.get("cv_match_skills"):
                    txt(f"Compétences CV : {str(job['cv_match_skills'])[:92]}", 53, y, 8, False, (75, 91, 99)); y += 12
                if job.get("adem_label"):
                    txt("ADEM | métier en pénurie (signal indicatif)", 53, y, 8, True, (35, 111, 72)); y += 13
                txt(f"{job.get('source','')}   ·   {job.get('zones_detectees','')}", 53, y, 8, False, (92, 103, 108)); y += 12
                if job.get("contact_emails"):
                    txt(f"Contact: {str(job['contact_emails'])[:72]}", 53, y, 8, False, (92, 103, 108)); y += 12
                published = str(job.get("published", ""))[:10]
                txt(f"{published}   ·   Ouvrir l’offre", 53, y, 8, False, (32, 104, 147), str(job.get("link", ""))); y += 22
        y += 7
    if stream: pages.append((bytes(stream), links))
    # Footer/page number after all pages have been laid out.
    objects: list[bytes] = [b""]
    def add(value: bytes) -> int:
        objects.append(value); return len(objects) - 1
    catalog_id, pages_id = add(b""), add(b"")
    regular = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    page_ids = []
    for page_num, (content, annotations) in enumerate(pages, 1):
        content += f"0.790 0.820 0.800 rg BT /F1 8 Tf 42 25 Td (Job Hunter · {page_num} / {len(pages)}) Tj ET\n".encode()
        content_id = add(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream")
        ann_ids = []
        for x1, y1, x2, y2, url in annotations:
            uri = url.replace("\\", "%5C").replace("(", "%28").replace(")", "%29")
            ann_ids.append(add(f"<< /Type /Annot /Subtype /Link /Rect [{x1:.1f} {y1:.1f} {x2:.1f} {y2:.1f}] /Border [0 0 0] /A << /S /URI /URI ({uri}) >> >>".encode("latin-1", "replace")))
        annots = b" /Annots [" + b" ".join(f"{i} 0 R".encode() for i in ann_ids) + b"]" if ann_ids else b""
        page_ids.append(add(b"<< /Type /Page /Parent " + f"{pages_id} 0 R".encode() + b" /MediaBox [0 0 595 842] /Resources << /Font << /F1 " + f"{regular} 0 R /F2 {bold} 0 R".encode() + b" >> >> /Contents " + f"{content_id} 0 R".encode() + annots + b" >>"))
    objects[catalog_id] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objects[pages_id] = b"<< /Type /Pages /Kids [" + b" ".join(f"{i} 0 R".encode() for i in page_ids) + f"] /Count {len(page_ids)} >>".encode()
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"); offsets = [0]
    for obj in objects[1:]:
        offsets.append(len(output)); output.extend(f"{len(offsets) - 1} 0 obj\n".encode()); output.extend(obj); output.extend(b"\nendobj\n")
    xref = len(output); output.extend(f"xref\n0 {len(objects)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]: output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(objects)} /Root {catalog_id} 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(output)


def summary_message(jobs: list[dict], followups: list[tuple[str, dict]] | None = None) -> str:
    types = Counter(j["type"] for j in jobs)
    places = Counter(str(j["lieu_principal"]) for j in jobs)
    place_lines = "\n".join(f"• {place}: {count}" for place, count in places.most_common())
    adem = sum(bool(j.get("adem") or j.get("adem_label")) for j in jobs)
    agency = sum(str(j.get("source_category", "")).lower().find("cabinet") >= 0 or str(j.get("source_category", "")).lower().find("agence") >= 0 for j in jobs)
    top = sorted(jobs, key=lambda job: (int(job.get("cv_match_percent", 0)), int(job.get("score", 0))), reverse=True)[:5]
    top_lines = "\n".join(f"{index}. {j.get('title', 'Offre')} · {j.get('lieu_principal', '')} · CV {j.get('cv_match_percent', 0)}%\n{j.get('link', '')}" for index, j in enumerate(top, 1))
    fast = [job for job in jobs if job.get("fast_track") or job.get("fast_track_label")]
    fast_lines = "\n".join(f"⚡ {job.get('title', 'Offre')} · {job.get('lieu_principal', '')} · CV {job.get('cv_match_percent', 0)}%\n{job.get('link', '')}" for job in fast[:5])
    followup_lines = "\n".join(f"• {record.get('title', ident)} · {record.get('next_followup_date', 'à relancer')} · {record.get('link', '')}" for ident, record in (followups or []))
    return (f"🔎 {len(jobs)} nouvelle(s) opportunité(s)\n"
            + (f"FAST-TRACK (< 24h):\n{fast_lines}\n\n" if fast else "")
            + (f"RELANCES À FAIRE :\n{followup_lines}\n\n" if followup_lines else "")
            + f"Freelance: {types['FREELANCE']} | Emploi/CDI: {types['EMPLOI / CDI']}\n"
            f"Luxembourg/ADEM: {adem} | Agences/ESN: {agency}\n"
            f"Par lieu:\n{place_lines or '• Aucun résultat'}\n\nTop opportunités:\n{top_lines}\n\nRapports PDF et CSV en pièces jointes.")
