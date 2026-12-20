"""Verify the complete published evaluations offline. No model access or files under runs/."""
from contextlib import redirect_stdout
import io

from casebook import CASES
from experiments import address_check, endurance, reader, stability
from experiments.archive import RESULTS, require, verify


def main():
    print("核对历史实验、三批重复评测和延长轨迹……", flush=True)
    with redirect_stdout(io.StringIO()):
        require(reader.render(*verify()) == (RESULTS / "index.html").read_text(encoding="utf8"),
                "Historical evidence reader has changed")
        groups = {s: stability.archive(s)[0] for s in stability.SERIES}
        tails = {(s, c): endurance.replay(c, False, s) for s in endurance.SERIES for c in CASES}
        address_check.main(["--check"])

    print("已核对历史阅读页及三批新增实验。新增 27 条轨迹、216 份匿名评阅、2160 项评分。")
    print("下表为同组分差，正值表示新版得分较高。每项满分 5 分。")
    print("版本      对照         对白   回应   节奏   知识   因果   剧本")
    for series, data in groups.items():
        for key, pair in data["comparisons"].items():
            diff = (pair["overall"][k]["diff"] for k in ("dialogue", "RE", "PC", "KB", "CA", "script"))
            print(f"{series:9} {key:10} " + " ".join(f"{x:+6.2f}" for x in diff))
    print(f"已验证 {len(tails)} 条延长记录和银行点名复测。下列第三批统计独立于盲评。")
    print("实验      案名       主行动   新增材料  首次具备正确解释的材料   结案")
    for (series, c), row in tails.items():
        if "eligible_after" not in row:
            continue
        first = min(row["eligible_after"]["correct"], default="—")
        print(f"{endurance.SERIES[series][0]:9} {c:9} {row['steps']:4} {len(row['acquired']):9} "
              f"{str(first):>12}              {row['outcome'] or '尚未结案'}")


if __name__ == "__main__":
    main()
