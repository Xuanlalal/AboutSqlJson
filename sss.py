import os, glob, pyserini
jar_dir = os.path.join(os.path.dirname(pyserini.__file__), "resources", "jars")
print("jar_dir:", jar_dir)
print("jars:", [os.path.basename(p) for p in glob.glob(os.path.join(jar_dir, "*.jar"))])