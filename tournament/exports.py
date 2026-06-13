from io import BytesIO
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .outcomes import build_played_bids_data


GREEN = "0B4C38"
GREEN_DARK = "06251D"
LIME = "C9F36A"
PALE_GREEN = "EAF2ED"
PALE_ALT = "F7FAF8"
WHITE = "FFFFFF"
TEXT = "10231D"
MUTED = "61716B"
THIN_BORDER = Border(bottom=Side(style="thin", color="DDE7E1"))


def _base_workbook(title, subtitle, data):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = title
    sheet.sheet_view.showGridLines = False
    sheet.sheet_properties.outlinePr.summaryBelow = False

    user_count = max(len(data["users"]), 1)
    last_column = get_column_letter(user_count + 1)
    sheet.merge_cells(f"A1:{last_column}1")
    sheet["A1"] = title
    sheet["A1"].font = Font(size=20, bold=True, color=WHITE)
    sheet["A1"].fill = PatternFill("solid", fgColor=GREEN_DARK)
    sheet["A1"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[1].height = 34

    sheet.merge_cells(f"A2:{last_column}2")
    sheet["A2"] = subtitle
    sheet["A2"].font = Font(size=10, color=MUTED)
    sheet["A2"].alignment = Alignment(vertical="center")
    sheet.row_dimensions[2].height = 22
    return workbook, sheet


def _style_header(row):
    for cell in row:
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.font = Font(bold=True, color=WHITE)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER


def _style_data_row(row, fill=None, bold=False):
    for cell in row:
        if fill:
            cell.fill = PatternFill("solid", fgColor=fill)
        cell.font = Font(bold=bold, color=TEXT)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = THIN_BORDER
    row[0].alignment = Alignment(horizontal="left", vertical="center")


def _finalize_columns(sheet, user_count):
    sheet.column_dimensions["A"].width = 31
    for column in range(2, user_count + 2):
        sheet.column_dimensions[get_column_letter(column)].width = 15


def summary_workbook():
    data = build_played_bids_data()
    workbook, sheet = _base_workbook(
        "FIFAkumpels Summary",
        "Settled bets only. Point balances across all users sum to zero.",
        data,
    )

    header = ["Description", *[user.nickname for user in data["users"]]]
    sheet.append([])
    sheet.append(header)
    _style_header(sheet[4])
    sheet.row_dimensions[4].height = 25

    for index, line in enumerate(data["summary_lines"], start=5):
        sheet.append([line["label"], *line["values"]])
        fill = PALE_GREEN if line.get("is_balance") else (
            PALE_ALT if index % 2 else None
        )
        _style_data_row(sheet[index], fill=fill, bold=bool(line.get("is_balance")))
        sheet.row_dimensions[index].height = 23

    sheet.freeze_panes = "B5"
    sheet.auto_filter.ref = f"A4:{get_column_letter(len(header))}{sheet.max_row}"
    _finalize_columns(sheet, len(data["users"]))
    return workbook


def _match_description(match, time_zone):
    kickoff = match["kickoff"].astimezone(ZoneInfo(time_zone)).strftime(
        "%d.%m.%Y %H:%M"
    )
    home_score = match["home_score"] if match["home_score"] is not None else "?"
    away_score = match["away_score"] if match["away_score"] is not None else "?"
    return (
        f"{kickoff} | {match['home']['tla'] or match['home']['name']} "
        f"{home_score} : {away_score} "
        f"{match['away']['tla'] or match['away']['name']}"
    )


def detailed_workbook(time_zone="Europe/Zurich"):
    data = build_played_bids_data()
    workbook, sheet = _base_workbook(
        "FIFAkumpels Detailed",
        "Bold rows show each match balance. Expand grouped rows for the full distribution.",
        data,
    )

    header = ["Matches", *[user.nickname for user in data["users"]]]
    sheet.append([])
    sheet.append(header)
    _style_header(sheet[4])
    sheet.row_dimensions[4].height = 25

    detail_fields = (
        ("Bet", "prediction_text"),
        ("Bet price", "bet_price"),
        ("Clean win points", "win_points"),
        ("Second prize points", "second_prize_points"),
        ("Returned points", "returned_points"),
    )

    row_number = 5
    for settlement_index, settlement in enumerate(data["settlements"]):
        sheet.append(
            [
                _match_description(settlement["match"], time_zone),
                *[
                    cell["balance"] if cell["did_bet"] else "–"
                    for cell in settlement["cells"]
                ],
            ]
        )
        summary_fill = PALE_GREEN if settlement_index % 2 == 0 else "DDEBE3"
        _style_data_row(sheet[row_number], fill=summary_fill, bold=True)
        sheet.row_dimensions[row_number].height = 24
        sheet.row_dimensions[row_number].collapsed = True
        summary_row = row_number
        row_number += 1

        detail_start = row_number
        for label, field in detail_fields:
            values = []
            for cell in settlement["cells"]:
                if not cell["did_bet"]:
                    values.append("–")
                else:
                    values.append(cell[field])
            sheet.append([label, *values])
            _style_data_row(sheet[row_number], fill=PALE_ALT, bold=False)
            sheet[row_number][0].font = Font(italic=True, color=MUTED)
            sheet.row_dimensions[row_number].height = 21
            row_number += 1

        detail_end = row_number - 1
        sheet.row_dimensions.group(detail_start, detail_end, hidden=True)
        sheet.row_dimensions[summary_row].collapsed = True

    sheet.freeze_panes = "B5"
    _finalize_columns(sheet, len(data["users"]))
    sheet.column_dimensions["A"].width = 46
    return workbook


def workbook_bytes(workbook):
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()
