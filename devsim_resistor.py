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

    device = "d1"
    region = "r1"

    length_cm = length_um * 1e-4
    dx = length_cm / 100.0

    # --- 1. 创建 1D 网格 ---
    devsim.create_1d_mesh(mesh="m1")
    devsim.add_1d_mesh_line(mesh="m1", pos=0.0, ps=dx, tag="left")
    devsim.add_1d_mesh_line(mesh="m1", pos=length_cm, ps=dx, tag="right")
    devsim.add_1d_contact(mesh="m1", name="left", tag="left", material="metal")
    devsim.add_1d_contact(mesh="m1", name="right", tag="right", material="metal")
    devsim.add_1d_region(mesh="m1", material="Si", region=region,
                         tag1="left", tag2="right")
    devsim.finalize_mesh(mesh="m1")
    devsim.create_device(mesh="m1", device=device)

    # --- 2. 物理常数 ---
    permittivity = 11.7 * 8.854187817e-14   # 硅的绝对介电常数 (F/cm)
    q = 1.602176634e-19                     # 电子电荷 (C)
    mobility = 1000.0                       # 迁移率 (cm^2/(V·s))
    sigma = q * doping_cm3 * mobility       # 电导率 (S/cm)

    # --- 3. 关键：在创建任何边模型“之前”，把参数注册到区域 ---
    # 介电常数（DField 依赖它，必须先设置，否则就报 Permittivity not available）
    devsim.set_parameter(device=device, region=region,
                         name="Permittivity", value=permittivity)
    # 接触偏置同样设在区域级，与官方 cap1d 示例一致
    devsim.set_parameter(device=device, region=region,
                         name="left_bias", value=0.0)
    devsim.set_parameter(device=device, region=region,
                         name="right_bias", value=0.0)

    # --- 4. 解变量与边模型 ---
    devsim.node_solution(device=device, region=region, name="Potential")
    devsim.edge_from_node_model(device=device, region=region,
                                node_model="Potential")

    devsim.edge_model(device=device, region=region, name="ElectricField",
                      equation="(Potential@n0 - Potential@n1)*EdgeInverseLength")
    devsim.edge_model(device=device, region=region,
                      name="ElectricField:Potential@n0",
                      equation="EdgeInverseLength")
    devsim.edge_model(device=device, region=region,
                      name="ElectricField:Potential@n1",
                      equation="-EdgeInverseLength")

    devsim.edge_model(device=device, region=region, name="DField",
                      equation="Permittivity*ElectricField")
    # 用官方的 diff 自动求导，避免手写导数符号出错
    devsim.edge_model(device=device, region=region,
                      name="DField:Potential@n0",
                      equation="diff(Permittivity*ElectricField, Potential@n0)")
    devsim.edge_model(device=device, region=region,
                      name="DField:Potential@n1",
                      equation="-DField:Potential@n0")

    # 电导与传导电流密度（不参与组装，仅用于提取电阻电流）
    devsim.edge_model(device=device, region=region, name="Conductivity",
                      equation=f"{sigma:.16g}")
    devsim.edge_model(device=device, region=region, name="CurrentDensity",
                      equation="Conductivity*ElectricField")

    # --- 5. 体方程（泊松方程，静电部分） ---
    devsim.equation(device=device, region=region, name="PotentialEquation",
                    variable_name="Potential", edge_model="DField",
                    variable_update="default")

    # --- 6. 接触边界条件 ---
    for c in ("left", "right"):
        devsim.contact_node_model(device=device, contact=c,
                                  name=f"{c}_bc",
                                  equation=f"Potential - {c}_bias")
        devsim.contact_node_model(device=device, contact=c,
                                  name=f"{c}_bc:Potential", equation="1")
        devsim.contact_equation(device=device, contact=c,
                                name="PotentialEquation",
                                node_model=f"{c}_bc",
                                edge_charge_model="DField")

    # --- 7. 电压扫描 ---
    step_count = int(round((v_end - v_start) / v_step)) + 1
    step_count = max(1, min(step_count, 50))

    area_cm2 = area_um2 * 1e-8
    voltages = []
    currents_mA = []

    for i in range(step_count):
        v_cur = v_start + i * v_step
        devsim.set_parameter(device=device, region=region,
                             name="right_bias", value=v_cur)
        devsim.solve(type="dc", absolute_error=1e-12, relative_error=1e-12,
                     maximum_iterations=30)

        j_vals = devsim.get_edge_model_values(device=device, region=region,
                                              name="CurrentDensity")
        j = j_vals[len(j_vals) // 2] if j_vals else 0.0
        i_ma = abs(j) * area_cm2 * 1000.0
        voltages.append(round(v_cur, 6))
        currents_mA.append(float(i_ma))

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
