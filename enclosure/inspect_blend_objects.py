import bpy
from mathutils import Vector

for o in sorted(bpy.data.objects, key=lambda x: x.name):
    bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
    xs = [p.x for p in bb]
    ys = [p.y for p in bb]
    zs = [p.z for p in bb]
    print(
        f"{o.name}: "
        f"x[{min(xs)*10:.0f},{max(xs)*10:.0f}] "
        f"y[{min(ys)*10:.0f},{max(ys)*10:.0f}] "
        f"z[{min(zs)*10:.0f},{max(zs)*10:.0f}] mm"
    )
