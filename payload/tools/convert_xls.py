"""IPA 非機能要求グレード 2018 活用シート（.xls）を .xlsx に作り直す（値・結合・列幅・行の高さ・太字・折り返し・塗り）。

  uv run python tools/convert_xls.py <元の .xls> <出力の .xlsx>

公的な様式を templates/public/ に置くときに 1 度だけ使う（templates/public/NOTICE.md）。openpyxl は .xls を読めないため。
"""
import sys, xlrd, openpyxl
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
src, dst = sys.argv[1], sys.argv[2]
b = xlrd.open_workbook(src, formatting_info=True)
wb = openpyxl.Workbook(); wb.remove(wb.active)
thin = Side(style="thin", color="999999")
for s in b.sheets():
    ws = wb.create_sheet(s.name[:31])
    for c, ci in s.colinfo_map.items():
        ws.column_dimensions[get_column_letter(c + 1)].width = round(ci.width / 256, 1)
    for r, ri in s.rowinfo_map.items():
        if ri.height:
            ws.row_dimensions[r + 1].height = ri.height / 20
    for r in range(s.nrows):
        for c in range(s.ncols):
            v = s.cell_value(r, c)
            if v == "" and s.cell_type(r, c) == xlrd.XL_CELL_BLANK and s.cell_xf_index(r, c) == 15:
                continue
            cell = ws.cell(row=r + 1, column=c + 1, value=(v if v != "" else None))
            xf = b.xf_list[s.cell_xf_index(r, c)]
            f = b.font_list[xf.font_index]
            cell.font = Font(bold=bool(f.bold), size=f.height / 20 if f.height else None)
            cell.alignment = Alignment(wrap_text=bool(xf.alignment.text_wrapped), vertical="top")
            bg = xf.background.pattern_colour_index
            rgb = b.colour_map.get(bg)
            if xf.background.fill_pattern and rgb:
                cell.fill = PatternFill("solid", fgColor="%02X%02X%02X" % rgb)
            if xf.border.left_line_style or xf.border.top_line_style:
                cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for (r0, r1, c0, c1) in s.merged_cells:
        ws.merge_cells(start_row=r0 + 1, end_row=r1, start_column=c0 + 1, end_column=c1)
wb.properties.creator = "GrowthNow ハーネス（IPA 非機能要求グレード 2018 活用シートを xlsx に変換）"
wb.save(dst)
print("書いた", dst, [ws.title for ws in wb.worksheets])
