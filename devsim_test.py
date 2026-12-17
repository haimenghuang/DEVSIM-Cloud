import devsim

print("DEVSIM version:", getattr(devsim, "__version__", "unknown"))

# 1. 创建 1D 网格并设置两端位置
devsim.create_1d_mesh(mesh="m1")
devsim.add_1d_mesh_line(mesh="m1", pos=0.0, ps=1e-5, tag="left")
devsim.add_1d_mesh_line(mesh="m1", pos=1e-5, ps=1e-5, tag="right")

# 2. 两端各加一个接触电极
devsim.add_1d_contact(
    mesh="m1", name="left_contact", tag="left", material="metal"
)
devsim.add_1d_contact(
    mesh="m1", name="right_contact", tag="right", material="metal"
)

# 3. 必须在 finalize_mesh 之前指定区域
devsim.add_1d_region(
    mesh="m1", material="Si", region="r1", tag1="left", tag2="right"
)

# 4. 完成网格并创建器件
devsim.finalize_mesh(mesh="m1")
devsim.create_device(mesh="m1", device="d1")

# 5. 读取节点体积，验证网格已正常建立
node_volume = devsim.get_node_model_values(
    device="d1",
    region="r1",
    name="NodeVolume"
)
print("NodeVolume count:", len(node_volume))
print("First few NodeVolume:", node_volume[:3])
print("DEVSIM basic test OK")
