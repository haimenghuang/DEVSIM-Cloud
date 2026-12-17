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

    # 单位换算：DEVSIM 默认长度单位是 cm
    length_cm = length_um * 1e-4
    dx = length_cm / 100.0

    # 1D 网格
    devsim.create_1d_mesh(mesh="m1")
    devsim.add_1d_mesh_line(mesh="m1", pos=0.0, ps=dx, tag="left")
    devsim.add_1d_mesh_line(mesh="m1", pos=length_cm, ps=dx, tag="right")
    devsim.add_1d_contact(mesh="m1", name="left", tag="left", material="metal")
    devsim.add_1d_contact(mesh="m1", name="right", tag="right", material="metal")
    devsim.add_1d_region(mesh="m1", material="Si", region="r1", tag1="left", tag2="right")
    devsim.finalize_mesh(mesh="m1")
    devsim.create_device(mesh="m1", device="d1")

    # 均匀电阻模型参数
    q = 1.602176634e-19
    mobility = 1000.0  # cm^2/(V*s)
    sigma = q * doping_cm3 * mobility  # S/cm

    devsim.node_solution(device="d1", region="r1", name="Potential")
    devsim.node_model(device="d1", region="r1", name="Charge", equation="0.0")
    devsim.edge_model(
        device="d1",
        region="r1",
        name="ElectricField",
        equation="-(Potential@n0-Potential@n1)*EdgeInverseLength"
    )
    devsim.edge_model(
        device="d1",
        region="r1",
        name="Conductivity",
        equation=f"{sigma:.16g}"
    )
    devsim.edge_model(
        device="d1",
        region="r1",
        name="CurrentDensity",
        equation="Conductivity*ElectricField"
    )
    devsim.equation(
        device="d1",
        region="r1",
        name="PotentialEquation",
        variable_name="Potential",
        node_model="Charge",
        edge_model="ElectricField",
        variable_update="log_damp"
    )

    devsim.contact_model(device="d1", contact="left", name="Potential", equation="0.0")

    step_count = int(round((v_end - v_start) / v_step)) + 1
    if step_count < 1:
        step_count = 1
    if step_count > 50:
        step_count = 50

    area_cm2 = area_um2 * 1e-8  # 1 um^2 = 1e-8 cm^2
    voltages = []
    currents_mA = []

    for i in range(step_count):
        v_cur = v_start + i * v_step
        devsim.contact_model(
            device="d1",
            contact="right",
            name="Potential",
            equation=f"{v_cur:.16g}"
        )
        devsim.solve(
            type="dc",
            absolute_error=1e-12,
            relative_error=1e-12,
            maximum_iterations=30
        )
        j_vals = devsim.get_edge_model_values(
            device="d1", region="r1", name="CurrentDensity"
        )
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
    send_callback({
        "job_id": job_id,
        "status": "done",
        "result": result
    })
    print("Simulation done")


if __name__ == "__main__":
    try:
        run()
    except Exception as e:
        job_id = int(os.environ.get("JOB_ID", "0"))
        print("Simulation failed:", e)
        send_callback({
            "job_id": job_id,
            "status": "failed",
            "error": str(e)
        })
        sys.exit(1)
