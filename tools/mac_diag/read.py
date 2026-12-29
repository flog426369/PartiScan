"""Temporary: reads a made-up score of 4 pages; argv[1] = threads announced."""
import os, random, re, subprocess, sys, time
sys.path.insert(0, os.getcwd()); sys.path.insert(0, "packaging/macos")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
def pages():
    import smoke_test as S
    for k in range(4):
        random.seed(k)
        def meas():
            out = []
            for m in range(24):
                a = ("<attributes><divisions>2</divisions><key><fifths>1</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>"
                     "<clef><sign>G</sign><line>2</line></clef></attributes>") if m == 0 else ""
                out.append(f'<measure number="{m+1}">{a}' + "".join(
                    f"<note><pitch><step>{random.choice('CDEFGAB')}</step><octave>{random.choice((4,5))}</octave></pitch><duration>1</duration><type>eighth</type></note>" for _ in range(8)) + "</measure>")
            return "".join(out)
        S._measures = meas; S.make_page(f"diag/p{k}.pg.png")
def main():
    if not os.path.exists("diag/p0.pg.png"): pages()
    from partiscan import cpu
    if len(sys.argv) > 1: cpu.threads = lambda: int(sys.argv[1])
    from partiscan.project import Project
    from partiscan.parallel_read import default_workers
    from partiscan.omr.homr_reader import homr_workers, _threads_per_model
    pr = Project()
    for k in range(4): pr.import_file(f"diag/p{k}.pg.png")
    t = time.time(); pr.read_pages(pr.pages)
    print("READ threads", cpu.threads(), "pages", default_workers(), "lines", homr_workers(), "th", _threads_per_model(),
          "seconds", round(time.time() - t, 1), "notes", sum(len(m.events) if hasattr(m, "events") else 0 for p in pr.score.parts for m in p.measures), flush=True)
    pr.close()
if __name__ == "__main__": main()
