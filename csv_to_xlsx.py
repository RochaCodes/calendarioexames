"""Le resultado.csv (gerado pelo CPLEX) e escreve a folha
'resultado_exames' do Dados.xlsx. Usado pelo run_win.bat e pode
ser reutilizado pelo run_mac.sh."""
import csv
import sys
from pathlib import Path

try:
    import openpyxl
except ImportError:
    sys.exit("ERRO: instala openpyxl  ->  python -m pip install openpyxl")

HERE     = Path(__file__).resolve().parent
csv_path = HERE / "resultado.csv"
xlsx     = HERE / "Dados.xlsx"

if not csv_path.exists():
    sys.exit(f"ERRO: {csv_path.name} nao foi gerado pelo CPLEX.")
if not xlsx.exists():
    sys.exit(f"ERRO: {xlsx.name} nao encontrado em {HERE}.")

with open(csv_path, encoding="utf-8") as f:
    rows = list(csv.DictReader(f, delimiter=";"))

wb = openpyxl.load_workbook(xlsx)
sheet = "resultado_exames"
ws = wb[sheet] if sheet in wb.sheetnames else wb.create_sheet(sheet)
if ws.max_row >= 1:
    ws.delete_rows(1, ws.max_row)

ws.append(["UC", "Dia", "Turno"])
for r in rows:
    turno = "Manha" if int(r["Turno"]) == 1 else "Tarde"
    ws.append([r["UC"], int(r["Dia"]), turno])

for col, width in zip("ABC", [12, 8, 10]):
    ws.column_dimensions[col].width = width

wb.save(xlsx)
print(f"Resultados escritos em {xlsx.name} (folha '{sheet}'): {len(rows)} linhas.")
