#!/usr/bin/env python3
"""
Recipe PDF Generator CLI
Generates publication-quality single-page 8.5" x 11" printable recipe PDFs via ReportLab.
"""

import os
import sys
import json
import argparse
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
)

PALETTES = {
    "bbq": {
        "primary": colors.HexColor("#7A1C0A"),    # Deep crimson/mahogany
        "secondary": colors.HexColor("#A84216"),  # Warm amber/spice
        "dark": colors.HexColor("#222222"),
        "muted": colors.HexColor("#666666"),
        "card_bg": colors.HexColor("#FDFBF7"),
        "line": colors.HexColor("#E5DCCE"),
        "accent_bg": colors.HexColor("#F6EFE6"),
    },
    "poultry": {
        "primary": colors.HexColor("#5C2C16"),    # Roast brown
        "secondary": colors.HexColor("#8C4A20"),  # Cider amber
        "dark": colors.HexColor("#222222"),
        "muted": colors.HexColor("#666666"),
        "card_bg": colors.HexColor("#FDFBF7"),
        "line": colors.HexColor("#E5DCCE"),
        "accent_bg": colors.HexColor("#F6EFE6"),
    },
    "classic": {
        "primary": colors.HexColor("#2C3E50"),    # Slate / Midnight Navy
        "secondary": colors.HexColor("#34495E"),
        "dark": colors.HexColor("#222222"),
        "muted": colors.HexColor("#555555"),
        "card_bg": colors.HexColor("#FAFAFA"),
        "line": colors.HexColor("#E0E0E0"),
        "accent_bg": colors.HexColor("#F0F4F8"),
    }
}

def build_pdf(recipe_data, output_path):
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    doc = SimpleDocTemplate(
        output_path,
        pagesize=letter,
        rightMargin=36,
        leftMargin=36,
        topMargin=36,
        bottomMargin=36
    )

    theme_name = recipe_data.get("theme", "classic").lower()
    palette = PALETTES.get(theme_name, PALETTES["classic"])

    styles = getSampleStyleSheet()

    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=22,
        leading=26,
        textColor=palette["primary"],
        alignment=1
    )

    subtitle_style = ParagraphStyle(
        'DocSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5,
        leading=13.5,
        textColor=palette["muted"],
        alignment=1
    )

    card_title_style = ParagraphStyle(
        'CardTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=11,
        leading=15,
        textColor=palette["primary"]
    )

    body_style = ParagraphStyle(
        'CardBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=12,
        textColor=palette["dark"]
    )

    header_table_style = ParagraphStyle(
        'HeaderTh',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5,
        leading=11,
        textColor=colors.whitesmoke
    )

    story = []

    # Title & Subtitle Header
    title = recipe_data.get("title", "RECIPE")
    subtitle = recipe_data.get("subtitle", "")
    story.append(Paragraph(title.upper(), title_style))
    if subtitle:
        story.append(Spacer(1, 3))
        story.append(Paragraph(subtitle, subtitle_style))
    story.append(Spacer(1, 10))

    # Standard Side-by-Side Sections (Ingredients Left, Method Right)
    sections = recipe_data.get("sections", [])
    for sec in sections:
        ingr_rows = [
            [Paragraph("Amount", header_table_style), Paragraph("Ingredient", header_table_style)]
        ]
        for ingr in sec.get("ingredients", []):
            amt = ingr.get("amount", "")
            item = ingr.get("item", "")
            ingr_rows.append([
                Paragraph(f"<b>{amt}</b>", body_style),
                Paragraph(item, body_style)
            ])
        
        t_ingr = Table(ingr_rows, colWidths=[65, 175])
        t_ingr.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), palette["primary"]),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 3),
            ('TOPPADDING', (0, 0), (-1, -1), 3),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, palette["accent_bg"]]),
            ('GRID', (0, 0), (-1, -1), 0.5, palette["line"]),
        ]))

        # Instructions / Method column
        instructions = sec.get("instructions", [])
        if isinstance(instructions, list):
            inst_text = "<br/><br/>".join(instructions)
        else:
            inst_text = str(instructions)
        
        p_inst = Paragraph(inst_text, body_style)

        sec_box_data = [
            [
                Paragraph(f"<b>{sec.get('title', 'INGREDIENTS')}</b>", card_title_style),
                Paragraph(f"<b>{sec.get('method_title', 'METHOD')}</b>", card_title_style)
            ],
            [t_ingr, p_inst]
        ]
        t_sec = Table(sec_box_data, colWidths=[250, 290])
        t_sec.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), palette["card_bg"]),
            ('BOX', (0, 0), (-1, -1), 1, palette["secondary"]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('LINEBELOW', (0, 0), (-1, 0), 1, palette["line"]),
        ]))
        story.append(t_sec)
        story.append(Spacer(1, 10))

    # Optional Side-by-Side Meat Cards (e.g., Brisket vs. Pork)
    side_by_side = recipe_data.get("side_by_side", [])
    if side_by_side and len(side_by_side) == 2:
        col_cells = []
        for item in side_by_side:
            cell_content = [
                Paragraph(f"<b>{item.get('title', '')}</b>", card_title_style),
                Spacer(1, 4)
            ]
            for step in item.get("steps", []):
                cell_content.append(Paragraph(step, body_style))
                cell_content.append(Spacer(1, 3))
            col_cells.append(cell_content)
        
        t_sbs = Table([col_cells], colWidths=[265, 265])
        t_sbs.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), palette["card_bg"]),
            ('BOX', (0, 0), (0, 0), 1, palette["secondary"]),
            ('BOX', (1, 0), (1, 0), 1, palette["secondary"]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
        ]))
        story.append(t_sbs)
        story.append(Spacer(1, 10))

    # Optional Full-Width Card (e.g., Instant Pot Ribs or Pan Finish)
    fw_card = recipe_data.get("full_width_card")
    if fw_card:
        content = fw_card.get("content", "")
        if isinstance(content, list):
            content_text = "<br/><br/>".join(content)
        else:
            content_text = str(content)

        card_data = [
            [Paragraph(f"<b>{fw_card.get('title', 'NOTES')}</b>", card_title_style)],
            [Paragraph(content_text, body_style)]
        ]
        t_fw = Table(card_data, colWidths=[540])
        t_fw.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), palette["card_bg"]),
            ('BOX', (0, 0), (-1, -1), 1, palette["secondary"]),
            ('VALIGN', (0, 0), (-1, -1), 'TOP'),
            ('TOPPADDING', (0, 0), (-1, -1), 8),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('RIGHTPADDING', (0, 0), (-1, -1), 10),
            ('LINEBELOW', (0, 0), (-1, 0), 1, palette["line"]),
        ]))
        story.append(t_fw)

    doc.build(story)
    return output_path

def main():
    parser = argparse.ArgumentParser(description="Generate a clean, single-page recipe PDF.")
    parser.add_argument("--input", "-i", required=True, help="Path to input recipe JSON file.")
    parser.add_argument("--output", "-o", required=True, help="Path to output PDF file.")
    args = parser.parse_args()

    if not os.path.exists(args.input):
        print(f"Error: Input JSON file '{args.input}' not found.", file=sys.stderr)
        sys.exit(1)

    with open(args.input, "r", encoding="utf-8") as f:
        data = json.load(f)

    out_path = build_pdf(data, args.output)
    print(f"SUCCESS: Recipe PDF created at {out_path}")

if __name__ == "__main__":
    main()
