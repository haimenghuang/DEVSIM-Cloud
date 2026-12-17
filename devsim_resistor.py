import os
import sys
import json
import urllib.request
import devsim


def send_callback(payload):
    url = os.environ.get("CALLBACK_URL", "").strip()
    secret = os.environ.get("CALLBACK_SECRET", "").strip()
    if not url:
        print("No CALLBACK_URL, skip callback")
        return
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-callback-secret": secret
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            print("Callback status:", resp.status)
    except Exception as e:
        print("Callback failed:", e)


def run():
    job_id = int(os.environ["JOB_ID"])
    length_um = float(os.environ.get("LENGTH_UM", "1.0"))
    doping_cm3 = float(os.environ.get("DOPING_CM3", "1e16"))
    area_um2 = float(os.environ.get("AREA_UM2", "1.0"))
    v_start = float(os.environ.get("V_START", "0"))
    v_end = float(os.environ.get("V_END", "1.0"))
    v_step = float(os.environ.get("V_STEP", "0.1"))

    if length_um <= 0 or doping_cm3 <= 0 or area_um2 <= 0:
        raise ValueError("长度、掺杂浓度、截面积必须大于 0")
    if v_step == 0:
        raise ValueError("电压步长不能为 0")

    length_cm = length_um * 1e-4
    dx = length_cm / 100.0

    # --- 1. 创建 1D 网格并完成区域定义 ---
    devsim.create_1d_mesh(mesh="m1")
    devsim.add_1d_mesh_line(mesh="m1", pos=0.0, ps=dx, tag="left")
    devsim.add_1d_mesh_line(mesh="m1", pos=length_cm, ps=dx, tag="right")
    devsim.add_1d_contact(mesh="m1", name="left", tag="left", material="metal")
    devsim.add_1d_contact(mesh="m1", name="right", tag="right", material="metal")
    devsim.add_1d_region(mesh="m1", material="Si", region="r1", tag1="left", tag2="right")
    devsim.finalize_mesh(mesh="m1")
    devsim.create_device(mesh="m1", device="d1")

    # --- 2. 定义物理参数 ---
    permittivity = 11.7 * 8.854187817e-14  # 硅的介电常数 (F/cm)
    q = 1.602176634e-19
    mobility = 1000.0
    # 对于均匀电阻，使用电导率 sigma = q * doping * mobility
    sigma = q * doping_cm3 * mobility

    # --- 3. 创建解变量和必需的边模型 ---
    devsim.node_solution(device="d1", region="r1", name="Potential")
    devsim.edge_from_node_model(device="d1", region="r1", node_model="Potential")

    # 电场模型，并显式提供其关于节点电势的导数[reference:3]
    devsim.edge_model(device="d1", region="r1", name="ElectricField",
                      equation="(Potential@n0 - Potential@n1) * EdgeInverseLength")
    devsim.edge_model(device="d1", region="r1", name="ElectricField:Potential@n0",
                      equation="EdgeInverseLength")
    devsim.edge_model(device="d1", region="r1", name="ElectricField:Potential@n1",
                      equation="-EdgeInverseLength")

    # 位移场 DField 模型，用于接触方程，并定义其导数[reference:4]
    devsim.edge_model(device="d1", region="r1", name="DField",
                      equation="Permittivity * ElectricField")
    devsim.edge_model(device="d1", region="r1", name="DField:Potential@n0",
                      equation="Permittivity * ElectricField:Potential@n0")
    devsim.edge_model(device="d1", region="r1", name="DField:Potential@n1",
                      equation="Permittivity * ElectricField:Potential@n1")

    # 为电阻模型额外定义一个电导边模型，用于后续提取电流
    devsim.edge_model(device="d1", region="r1", name="Conductivity",
                      equation=f"{sigma:.16g}")
    devsim.edge_model(device="d1", region="r1", name="CurrentDensity",
                      equation="Conductivity * ElectricField")

    # --- 4. 创建体方程 ---
    # 使用 DField 作为边模型，这与官方电容示例一致，数值上更稳定[reference:5]
    devsim.equation(device="d1", region="r1", name="PotentialEquation",
                    variable_name="Potential", edge_model="DField",
                    variable_update="default")

    # --- 5. 设置接触边界条件 ---
    for c in ("left", "right"):
        # 定义接触节点模型，将电势固定在偏置电压
        devsim.contact_node_model(device="d1", contact=c,
                                   name=f"{c}_bc",
                                   equation=f"Potential - {c}_bias")
        # 定义导数，有助于牛顿迭代的收敛[reference:6]
        devsim.contact_node_model(device="d1", contact=c,
                                   name=f"{c}_bc:Potential", equation="1")
        # 将接触模型关联到方程
        devsim.contact_equation(device="d1", contact=c, name="PotentialEquation",
                                node_model=f"{c}_bc", edge_charge_model="DField")

    # --- 6. 设置参数并进行电压扫描 ---
    devsim.set_parameter(device="d1", region="r1", name="left_bias", value="0.0")

    step_count = int(round((v_end - v_start) / v_step)) + 1
    step_count = max(1, min(step_count, 50))

    area_cm2 = area_um2 * 1e-8
    voltages = []
    currents_mA = []

    for i in range(step_count):
        v_cur = v_start + i * v_step
        devsim.set_parameter(device="d1", region="r1", name="right_bias", value=f"{v_cur:.16g}")
        devsim.solve(type="dc", absolute_error=1e-12, relative_error=1e-12, maximum_iterations=30)

        # 提取电流密度并转换为 mA
        j_vals = devsim.get_edge_model_values(device="d1", region="r1", name="CurrentDensity")
        j = j_vals[len(j_vals) // 2] if j_vals else 0.0
        i_mA = abs(j) * area_cm2 * 1000.0
        voltages.append(round(v_cur, 6))
        currents_mA.append(float(i_mA))

    result = {
        "voltages": voltages,
        "currents_mA": currents_mA,
        "meta": {
            "length_um": length_um,
            "doping_cm3": doping_cm3,
            "area_um2": area_um2,
            "mobility_cm2_Vs": mobility,
            "conductivity_S_cm": sigma
        }
    }
    send_callback({"job_id": job_id, "status": "done", "result": result})
    print("Simulation done")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        job_id = int(os.environ.get("JOB_ID", "0"))
        print("Simulation failed:", e)
        send_callback({"job_id": job_id, "status": "failed", "error": str(e)})
        sys.exit(1)
