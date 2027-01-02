import pstats, glob, sys
d = sys.argv[1]
for f in glob.glob(d + "/*.json"): print(open(f).read().strip())
fs = sorted(glob.glob(d + "/*.prof")); s = pstats.Stats(fs[0])
for f in fs[1:]: s.add(f)
s.sort_stats("tottime").print_stats(60); s.sort_stats("cumtime").print_stats(r"payload/tools", 110); s.sort_stats("cumtime").print_stats(r"(subprocess|yaml/__init__|shutil|copy|ast|zipfile|openpyxl/(reader|writer)|lxml|pptx/api|docx/api).*", 60)
