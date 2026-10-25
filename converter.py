import os
import sys


for i in os.listdir("./"):
    if i.endswith(".ui"):
        os.system(f"pyside6-uic {i} -o ui_{i.replace('.ui', '.py')}")
        