import cProfile, pstats, sys, os, time
sys.path.insert(0, os.path.dirname(__file__))
import kit
import poses_photo
slug = sys.argv[sys.argv.index("--") + 1]
body, rig = kit.load()
t = time.time()
pr = cProfile.Profile()
pr.enable()
poses_photo.build(rig, slug, 1)
pr.disable()
print("BUILD_SECONDS", round(time.time() - t, 1))
pstats.Stats(pr).sort_stats("cumulative").print_stats(25)
