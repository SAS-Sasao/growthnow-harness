import cProfile, os, resource, atexit, collections, json, time
P = None
def pytest_sessionstart(session):
    global P
    if os.environ.get("PYTEST_XDIST_WORKER"):
        P = cProfile.Profile(); P.enable()
def pytest_sessionfinish(session):
    if P:
        P.disable(); w = os.environ["PYTEST_XDIST_WORKER"]; d = os.environ["PROF_OUT"]
        P.dump_stats(f"{d}/{w}.prof")
        a, b = resource.getrusage(resource.RUSAGE_SELF), resource.getrusage(resource.RUSAGE_CHILDREN)
        print(json.dumps({"worker": w, "self": a.ru_utime + a.ru_stime, "self_sys": a.ru_stime, "children": b.ru_utime + b.ru_stime}), file=open(f"{d}/{w}.json", "w"))
