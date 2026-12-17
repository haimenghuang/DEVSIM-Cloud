import devsim

print("DEVSIM version:", getattr(devsim, "__version__", "unknown"))

# 创建一个最简单的 1D 网格和设备
devsim.create_1d_mesh(mesh="m1")
devsim.add_1d_mesh_line(mesh="m1", pos=0.0, ps=1e-5, tag="left")
devsim.add_1d_mesh_line(mesh="m1", pos=1e-5, ps=1e-5, tag="right")
devsim.finalize_mesh(mesh="m1")
devsim.create_device(mesh="m1", device="d1")
devsim.define_region(mesh="m1", region="r1", material="Si", tag1="left", tag2="right")

node_count = devsim.get_node_model_values(device="d1", region="r1", name="NodeVolume")
print("NodeVolume count:", len(node_count))
print("First few NodeVolume:", node_count[:3])
print("DEVSIM basic test OK")
