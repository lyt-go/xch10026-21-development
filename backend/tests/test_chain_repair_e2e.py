"""断链检索与补正回执端到端校验脚本。

自带独立服务（临时数据库、端口 8010），覆盖需求描述的全部场景：
  1. 断链检索按实际层级筛选：P60 缺项目（同名两份立项），P61 不混入缺项目。
  2. 未签认前东西两项目结题均被拒绝；只有西坡收料也继续等待。
  3. 同一孔同一层重复办理只生成一份回执（翻页/重提交幂等）。
  4. 两份材料都可核真但不形成归属签署；签署须显式归属并说明理由。
  5. 东坡验收员沿原转交签署一次归属，保留西坡材料及处理理由。
  6. 签认后 P60 只进入东坡实际钻孔清单，两项目分别结题。
  7. 转回归属组路径：复核中列出待核责任及材料，两边均不能用 P62。
  8. 只填入一个同名项目不能直接结掉原待办。
  9. P61 地下材料缺失：资料员补齐材料后从原钻孔链路确认实际修复。

运行：.venv/bin/python tests/test_chain_repair_e2e.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8010"
BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PASSED = []


def check(name: str, condition: bool, detail: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    PASSED.append((name, condition))
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not condition:
        raise AssertionError(f"{name}: {detail}")


def req(method: str, path: str, body: dict | None = None) -> dict:
    data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
    request = urllib.request.Request(
        BASE + urllib.parse.quote(path, safe="/?=&"), data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return {"ok": False, "http_status": exc.code, "detail": exc.read().decode("utf-8")}


def wait_ready(timeout: float = 30.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(BASE + "/api/health", timeout=2) as resp:
                if resp.status == 200:
                    return
        except OSError:
            time.sleep(0.5)
    raise RuntimeError("服务启动超时")


def main() -> None:
    db_path = tempfile.mktemp(suffix=".sqlite3")
    env = dict(os.environ, WORKBENCH_DB=db_path)
    server = subprocess.Popen(
        [os.path.join(BACKEND_DIR, ".venv/bin/uvicorn"), "app.main:app",
         "--host", "127.0.0.1", "--port", "8010"],
        cwd=BACKEND_DIR, env=env,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    try:
        wait_ready()
        run_scenario()
    finally:
        server.terminate()
        server.wait(timeout=10)
        os.unlink(db_path) if os.path.exists(db_path) else None

    failed = [name for name, ok in PASSED if not ok]
    print(f"\n共 {len(PASSED)} 项校验，失败 {len(failed)} 项")
    sys.exit(1 if failed else 0)


def run_scenario() -> None:
    # ------------------------------------------------------------------
    print("\n== 1. 断链检索：按断开的实际层级筛选 ==")
    # ------------------------------------------------------------------
    res = req("GET", "/api/cross/broken-links?level=project_register&size=100")
    ids = [i["对象编号"] for i in res["items"]]
    check("缺项目列表包含 P60", "P60" in ids)
    check("缺项目列表不含 P61（项目归属正常）", "P61" not in ids)
    p60_item = next(i for i in res["items"] if i["对象编号"] == "P60")
    check("P60 断链层级为缺项目", p60_item["level"] == "project_register")
    check("P60 旧工点名对应两份真实立项", len(p60_item["candidates"]) == 2,
          json.dumps(p60_item["candidates"], ensure_ascii=False))
    check("P60 候选含东坡与西坡项目编号",
          {c["项目编号"] for c in p60_item["candidates"]} == {"PROJ-DP-060", "PROJ-XP-060"})

    res = req("GET", "/api/cross/broken-links?level=borehole_material&size=100")
    ids = [i["对象编号"] for i in res["items"]]
    check("地下材料缺失列表包含 P61", "P61" in ids)
    check("地下材料缺失列表不含 P60", "P60" not in ids)

    res_all = req("GET", "/api/cross/broken-links?size=100")
    check("层级汇总包含缺项目与地下材料缺失",
          {l["level"] for l in res_all["levels"]} >= {"project_register", "borehole_material"})

    # ------------------------------------------------------------------
    print("\n== 2. 归属岗未签认：东西两项目结题都继续等待 ==")
    # ------------------------------------------------------------------
    east = req("POST", "/api/project_register/4/actions", {"action": "结题归档"})
    check("东坡结题被拒绝（P60 归属未定）", not east["ok"] and "P60" in east["message"], east["message"])
    west = req("POST", "/api/project_register/5/actions", {"action": "结题归档"})
    check("西坡结题被拒绝（P60 归属未定）", not west["ok"] and "P60" in west["message"], west["message"])

    # ------------------------------------------------------------------
    print("\n== 3. 办理补正回执：同一孔同一层只受理一次 ==")
    # ------------------------------------------------------------------
    r1 = req("POST", "/api/cross/broken-links/repair",
             {"module": "borehole_record", "entry_id": 4, "level": "project_register",
              "受理岗位": "项目登记岗", "办理人": "资料员"})
    check("P60 回执受理成功", r1["ok"], r1["message"])
    check("回执状态为待补", r1["receipt"]["status"] == "待补")
    check("回执编号按孔与层级生成", r1["receipt"]["回执编号"] == "CR-P60-project_register")
    rid = r1["receipt"]["id"]

    r2 = req("POST", "/api/cross/broken-links/repair",
             {"module": "borehole_record", "entry_id": 4, "level": "project_register"})
    check("重复办理回查原回执（幂等）", r2["ok"] and r2["receipt"]["id"] == rid, r2["message"])
    r3 = req("POST", "/api/cross/broken-links/repair",
             {"module": "borehole_record", "entry_id": 4, "level": "project_register"})
    check("翻页后再次提交仍不产生两份改正结果", r3["receipt"]["id"] == rid)
    all_receipts = req("GET", "/api/cross/repairs?对象编号=P60")
    check("P60 只有一份回执", all_receipts["total"] == 1)

    # ------------------------------------------------------------------
    print("\n== 4. 两份材料都可核真，但都还没有形成归属签署 ==")
    # ------------------------------------------------------------------
    m1 = req("POST", f"/api/cross/repairs/{rid}/materials",
             {"材料名称": "勘探派工签认", "材料类型": "派工签认",
              "项目编号": "PROJ-DP-060", "提供人": "东坡验收员"})
    check("东坡派工签认核真通过", m1["ok"] and m1["receipt"]["材料清单"][0]["核真结果"] == "核真通过")
    m2 = req("POST", f"/api/cross/repairs/{rid}/materials",
             {"材料名称": "正式收料单", "材料类型": "收料单",
              "项目编号": "PROJ-XP-060", "提供人": "西坡资料员"})
    check("西坡收料单核真通过", m2["ok"] and m2["receipt"]["材料清单"][1]["核真结果"] == "核真通过")
    check("两份材料提交后回执仍待补（未形成归属签署）", m2["receipt"]["status"] == "待补")

    detail = req("GET", f"/api/cross/repairs/{rid}")
    check("回查本次受理：材料与提供人可查",
          [m["提供人"] for m in detail["材料清单"]] == ["东坡验收员", "西坡资料员"])
    check("原断链证据可查", "坡前工点岩土勘察" in detail["原断链"])

    east = req("POST", "/api/project_register/4/actions", {"action": "结题归档"})
    check("东坡还没显示补正，东坡结题仍被拒绝", not east["ok"], east["message"])
    west = req("POST", "/api/project_register/5/actions", {"action": "结题归档"})
    check("即使西坡已收料，西坡结题校验仍拒绝采用 P60", not west["ok"] and "P60" in west["message"],
          west["message"])

    # ------------------------------------------------------------------
    print("\n== 5. 存在两份材料时不能只按名称自动分配 ==")
    # ------------------------------------------------------------------
    s_no_reason = req("POST", f"/api/cross/repairs/{rid}/sign",
                      {"签署人": "东坡验收员", "归属项目编号": "PROJ-DP-060"})
    check("两份材料时签署须说明理由", not s_no_reason["ok"] and "理由" in s_no_reason["message"],
          s_no_reason["message"])
    s_bad_code = req("POST", f"/api/cross/repairs/{rid}/sign",
                     {"签署人": "东坡验收员", "归属项目编号": "PROJ-0001",
                      "处理理由": "试图归属到材料外项目"})
    check("归属项目须出自已核真材料", not s_bad_code["ok"], s_bad_code["message"])

    # ------------------------------------------------------------------
    print("\n== 6. 沿原转交继续，东坡验收员签署一次归属 ==")
    # ------------------------------------------------------------------
    t1 = req("POST", f"/api/cross/repairs/{rid}/transfer",
             {"目标岗位": "东坡验收员", "说明": "东坡验收员接手核验派工签认"})
    check("回执转交东坡验收员", t1["ok"] and t1["receipt"]["受理岗位"] == "东坡验收员")
    check("原转交轨迹保留", t1["receipt"]["转交记录"][0]["从"] == "项目登记岗")

    s1 = req("POST", f"/api/cross/repairs/{rid}/sign",
             {"签署人": "东坡验收员", "归属项目编号": "PROJ-DP-060",
              "处理理由": "西坡收料单仅证明材料流转，不构成归属签署"})
    check("东坡验收员签署归属成功", s1["ok"] and s1["restored"], s1["message"])
    receipt = s1["receipt"]
    check("回执状态已恢复", receipt["status"] == "已恢复")
    check("西坡材料及其处理理由保留",
          len(receipt["材料清单"]) == 2 and "材料流转" in receipt["处理理由"])

    s_again = req("POST", f"/api/cross/repairs/{rid}/sign",
                  {"签署人": "西坡验收员", "归属项目编号": "PROJ-XP-060", "处理理由": "重复签署"})
    check("归属只签署一次，不能重复签署", not s_again["ok"], s_again["message"])

    # 补正接口返回已恢复 → 从钻孔详情查实际关联的项目
    r4 = req("POST", "/api/cross/broken-links/repair",
             {"module": "borehole_record", "entry_id": 4, "level": "project_register"})
    check("补正接口返回已恢复", r4["restored"] and r4["receipt"]["id"] == rid)
    chain = req("GET", "/api/borehole/P60/chain")
    check("钻孔详情实际关联项目为东坡",
          chain["actual_project"]["status"] == "已确认"
          and chain["actual_project"]["project"]["项目编号"] == "PROJ-DP-060")
    check("钻孔链路保留补正回执证据",
          any(r["回执编号"] == "CR-P60-project_register" for r in chain["repair_receipts"]))

    res = req("GET", "/api/cross/broken-links?level=project_register&size=100")
    check("签认后 P60 不再出现在缺项目列表", "P60" not in [i["对象编号"] for i in res["items"]])

    # ------------------------------------------------------------------
    print("\n== 7. 分别从两个结题详情提交，核对实际列入的钻孔 ==")
    # ------------------------------------------------------------------
    east_list = req("GET", "/api/cross/project/4/boreholes")
    east_ids = {b["钻孔编号"]: b["归属状态"] for b in east_list["boreholes"]}
    check("P60 进入东坡实际钻孔清单且归属已确认", east_ids.get("P60") == "已确认",
          json.dumps(east_ids, ensure_ascii=False))
    check("东坡结题校验放行", east_list["closing_allowed"])
    west_list = req("GET", "/api/cross/project/5/boreholes")
    west_ids = [b["钻孔编号"] for b in west_list["boreholes"]]
    check("P60 不再列入西坡钻孔清单", "P60" not in west_ids)

    east = req("POST", "/api/project_register/4/actions", {"action": "结题归档"})
    check("东坡结题归档成功", east["ok"], east["message"])
    west = req("POST", "/api/project_register/5/actions", {"action": "结题归档"})
    check("西坡结题归档成功（不含 P60）", west["ok"], west["message"])
    check("P60 只在一个项目中结题",
          req("GET", "/api/cross/project/4/boreholes")["boreholes"][0]["钻孔编号"] == "P60"
          and "P60" not in [b["钻孔编号"] for b in req("GET", "/api/cross/project/5/boreholes")["boreholes"]])

    # ------------------------------------------------------------------
    print("\n== 8. 转回归属组路径：复核中两边均不能用（P62） ==")
    # ------------------------------------------------------------------
    created = req("POST", "/api/borehole_record",
                  {"values": {"钻孔编号": "P62", "所属项目": "坡前工点岩土勘察", "钻孔深度": "30m"}})
    check("P62 登记成功（同名项目引用存在）", created["ok"], created.get("message", ""))
    p62_id = created["entry"]["id"]

    rp62 = req("POST", "/api/cross/broken-links/repair",
               {"module": "borehole_record", "entry_id": p62_id, "level": "project_register"})
    check("P62 回执受理", rp62["ok"])
    rid62 = rp62["receipt"]["id"]
    req("POST", f"/api/cross/repairs/{rid62}/materials",
        {"材料名称": "正式收料单", "材料类型": "收料单", "项目编号": "PROJ-XP-060", "提供人": "西坡资料员"})
    east = req("POST", "/api/project_register/4/actions", {"action": "结题归档"})
    west = req("POST", "/api/project_register/5/actions", {"action": "结题归档"})
    check("只有西坡收料、归属岗未签认：东坡继续等待", not east["ok"] and "P62" in east["message"])
    check("只有西坡收料、归属岗未签认：西坡继续等待", not west["ok"] and "P62" in west["message"])

    req("POST", f"/api/cross/repairs/{rid62}/materials",
        {"材料名称": "勘探派工签认", "材料类型": "派工签认", "项目编号": "PROJ-DP-060", "提供人": "东坡验收员"})
    tg = req("POST", f"/api/cross/repairs/{rid62}/transfer", {"目标岗位": "归属组"})
    check("转回归属组后回执复核中", tg["ok"] and tg["receipt"]["status"] == "复核中")
    check("回执列出待核责任及材料",
          len(tg["待核责任"]["待核责任方"]) == 2 and len(tg["待核责任"]["待核材料"]) == 2,
          json.dumps(tg["待核责任"], ensure_ascii=False))
    detail62 = req("GET", f"/api/cross/repairs/{rid62}")
    check("两套原件和原转交保留",
          len(detail62["材料清单"]) == 2 and len(detail62["转交记录"]) == 1)

    east = req("POST", "/api/project_register/4/actions", {"action": "结题归档"})
    west = req("POST", "/api/project_register/5/actions", {"action": "结题归档"})
    check("归属组尚在复核：东坡不能用 P62", not east["ok"] and "P62" in east["message"])
    check("归属组尚在复核：西坡不能用 P62", not west["ok"] and "P62" in west["message"])

    sg = req("POST", f"/api/cross/repairs/{rid62}/sign",
             {"签署人": "归属组", "归属项目编号": "PROJ-XP-060",
              "处理理由": "两项目核对现场领用原件后确定归西坡"})
    check("归属组签认后 P62 确权", sg["ok"] and sg["restored"])
    west_list = req("GET", "/api/cross/project/5/boreholes")
    check("P62 确权后只进西坡清单",
          any(b["钻孔编号"] == "P62" and b["归属状态"] == "已确认" for b in west_list["boreholes"]))
    east_list = req("GET", "/api/cross/project/4/boreholes")
    check("P62 不进东坡清单", "P62" not in [b["钻孔编号"] for b in east_list["boreholes"]])

    # ------------------------------------------------------------------
    print("\n== 9. 只填入一个同名项目不能直接结掉原待办（P63） ==")
    # ------------------------------------------------------------------
    created = req("POST", "/api/borehole_record",
                  {"values": {"钻孔编号": "P63", "所属项目": "坡前工点岩土勘察", "钻孔深度": "26m"}})
    p63_id = created["entry"]["id"]
    rp63 = req("POST", "/api/cross/broken-links/repair",
               {"module": "borehole_record", "entry_id": p63_id, "level": "project_register",
                "补正引用值": "坡前工点岩土勘察"})
    check("只填同名项目，回执仍待补", rp63["ok"] and rp63["receipt"]["status"] == "待补",
          rp63["message"])
    res = req("GET", "/api/cross/broken-links?level=project_register&size=100")
    check("只填同名项目，断链仍在", "P63" in [i["对象编号"] for i in res["items"]])
    west = req("POST", "/api/project_register/5/actions", {"action": "结题归档"})
    check("只填同名项目，原待办未结、结题仍被拒", not west["ok"] and "P63" in west["message"],
          west["message"])
    # 归属类断链不能走直接确认修复结案
    c63 = req("POST", f"/api/cross/repairs/{rp63['receipt']['id']}/confirm", {"确认人": "资料员"})
    check("归属类断链须签署结案，不能直接确认修复", not c63["ok"], c63["message"])

    # ------------------------------------------------------------------
    print("\n== 10. P61 地下材料缺失：补齐后从原钻孔链路确认实际修复 ==")
    # ------------------------------------------------------------------
    rp61 = req("POST", "/api/cross/broken-links/repair",
               {"module": "borehole_record", "entry_id": 5, "level": "borehole_material"})
    check("P61 材料缺失回执受理", rp61["ok"] and rp61["receipt"]["status"] == "待补")
    rid61 = rp61["receipt"]["id"]
    c_early = req("POST", f"/api/cross/repairs/{rid61}/confirm", {"确认人": "资料员"})
    check("断链仍存在时不能确认修复", not c_early["ok"], c_early["message"])

    # 钻探日志登记受仪器标定约束，先把示例仪器标定到有效状态。
    for eq_id in (1, 2, 3):
        req("POST", f"/api/equipment_calib/{eq_id}/actions", {"action": "确认标定"})
    s1 = req("POST", "/api/stratum_layer",
             {"values": {"所属钻孔": "P61", "层序编号": "P61-1", "层底深度": "4.0m"}})
    check("P61 地层补录成功", s1["ok"], s1.get("message", ""))
    s2 = req("POST", "/api/soil_sample",
             {"values": {"样品编号": "SAMPLE-P61-1", "取样钻孔": "P61", "取样深度": "2.0m"}})
    check("P61 土样补录成功", s2["ok"], s2.get("message", ""))
    s3 = req("POST", "/api/drilling_log",
             {"values": {"钻孔编号": "P61", "钻进回次": "1", "进尺深度": "4.0m"}})
    check("P61 钻探日志补录成功", s3["ok"], s3.get("message", ""))
    res = req("GET", "/api/cross/broken-links?level=borehole_material&size=100")
    check("P61 补齐材料后退出材料缺失列表", "P61" not in [i["对象编号"] for i in res["items"]])
    c61 = req("POST", f"/api/cross/repairs/{rid61}/confirm", {"确认人": "资料员"})
    check("资料员确认实际修复，回执恢复", c61["ok"] and c61["restored"], c61["message"])
    chain61 = req("GET", "/api/borehole/P61/chain")
    check("P61 钻孔链路项目归属正常",
          chain61["actual_project"]["status"] == "已确认"
          and chain61["actual_project"]["project"]["项目编号"] == "PROJ-BP-061")

    # ------------------------------------------------------------------
    print("\n== 11. 证据回查：原断链及谁提供实际补正 ==")
    # ------------------------------------------------------------------
    detail = req("GET", f"/api/cross/repairs/{rid}")
    check("P60 原断链证据保留", "归属未定" in detail["原断链"] or "匹配到2条" in detail["原断链"])
    check("谁提供实际补正可查（东坡验收员提交派工签认）",
          any(m["提供人"] == "东坡验收员" and m["材料名称"] == "勘探派工签认"
              for m in detail["材料清单"]))
    check("归属签署人与签署时间可查",
          detail["归属签署人"] == "东坡验收员" and bool(detail["签署时间"]))
    done = req("GET", "/api/cross/repairs?status=已恢复")
    check("已恢复回执可回查", any(r["回执编号"] == "CR-P60-project_register" for r in done["items"]))


if __name__ == "__main__":
    main()
