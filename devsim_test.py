import devsim

print("DEVSIM version:", getattr(devsim, "__version__", "unknown"))

# 创建 1D 网格
devsim.create_1d_mesh(mesh="m1")
devsim.add_1d_mesh_line(mesh="m1", pos=0.0, ps=1e-5, tag="left")
devsim.add_1d_mesh_line(mesh="m1", pos=1e-5, ps=1e-5, tag="right")

# 1D 网格必须左右两端各有一个 contact
devsim.add_1d_contact(mesh="m1", name="left_contact", tag="left", material="metal")
devsim.add_1d_contact(mesh="m1", name="right_contact", tag="right", material="metal")

devsim.finalize_mesh(mesh="m1")
devsim.create_device(mesh="m1", device="d1")
devsim.define_region(
    mesh="m1",
    region="r1",
    material="Si",
    tag1="left",
    tag2="right"
)

# 简单检查网格节点数据
node_volume = devsim.get_node_model_values(
    device="d1",
    region="r1",
    name="NodeVolume"
)
print("NodeVolume count:", len(node_volume))
print("First few NodeVolume:", node_volume[:3])
print("DEVSIM basic test OK")
