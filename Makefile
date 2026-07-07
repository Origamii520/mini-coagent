.PHONY: test bench figures report all

test:
	python -m pytest tests -q

bench:
	python scripts/bench.py --csv report/results/bench_results.csv

figures:
	python scripts/generate_figures.py

report: figures
	cd report && xelatex -interaction=nonstopmode mini_coagent_report.tex
	python -c "import shutil; shutil.copyfile('report/mini_coagent_report.pdf', 'REPORT.pdf')"

all: test bench figures report
