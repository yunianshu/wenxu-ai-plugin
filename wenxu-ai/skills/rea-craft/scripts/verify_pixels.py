"""只读复算 Craft Anything 的零容差截图记录，不写文件或修改项目。"""

import argparse
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys


def load_pixels(path, digest):
    import numpy as np
    from PIL import Image

    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("截图哈希不符，请核对文件和前后顺序")
    with Image.open(BytesIO(data), formats=["PNG"]) as image:
        if image.mode not in ("RGB", "RGBA") or image.n_frames != 1 or "transparency" in image.info:
            raise ValueError("只支持单帧不透明 RGB 或 RGBA 截图")
        samples = np.asarray(image)
        if image.mode == "RGBA" and not np.all(samples[:, :, 3] == 255):
            raise ValueError("暂不处理含透明像素的截图")
        return samples[:, :, :3]


def verify(record, before, after):
    import numpy as np

    if record["operation"] != "web_pixels_compare":
        raise ValueError("记录类型不是 web_pixels_compare")
    params, result = record["params"], record["result"]
    if type(params["tolerance"]) is not int or params["tolerance"] != 0 or params["common_area"] is not False:
        raise ValueError("只支持零容差、整图对比")
    left = load_pixels(before, params["before_sha256"])
    right = load_pixels(after, params["after_sha256"])
    if left.shape != right.shape:
        raise ValueError("截图尺寸不一致")
    height, width, _ = left.shape
    # 按通道计算无符号差值，避免 uint8 相减时回绕。
    delta = np.maximum(left, right) - np.minimum(left, right)
    changed = np.any(delta, axis=2)
    count = int(np.count_nonzero(changed))
    box = None
    if count:
        xs = np.flatnonzero(changed.any(axis=0))
        ys = np.flatnonzero(changed.any(axis=1))
        box = dict(x=int(xs[0]), y=int(ys[0]), width=int(xs[-1] - xs[0] + 1), height=int(ys[-1] - ys[0] + 1))
    checks = dict(width=width, height=height, total_pixels=width * height, tolerance=0, comparable=True,
                  identical=count == 0, differing_pixels=count, changed_bounding_box=box,
                  difference_fraction=count / (width * height), max_channel_delta=int(delta.max()))
    for key, value in checks.items():
        actual = result[key]
        # JSON 布尔值不能当作像素数或浮点数。
        if key == "difference_fraction":
            valid_type = type(actual) in (int, float) and 0 <= actual <= 1
        elif key == "changed_bounding_box" and value is not None:
            # 字典比较会把 0.0、False 当作 0。坐标及尺寸也要逐项核实整数类型。
            valid_type = type(actual) is dict and all(type(v) is int for v in actual.values())
        else:
            valid_type = type(actual) is type(value)
        if not valid_type or actual != value:
            raise ValueError("独立计算结果与记录不符，检查 " + key)
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path, help="经授权的单条比较记录 JSON")
    parser.add_argument("before", type=Path, help="比较前的原始 PNG")
    parser.add_argument("after", type=Path, help="比较后的原始 PNG")
    args = parser.parse_args()
    try:
        record = json.loads(args.record.read_text(encoding="utf-8-sig"))
        result = verify(record, args.before, args.after)
    except ImportError:
        print("需要已安装 Pillow 和 NumPy 的 Python 环境。", file=sys.stderr)
        return 2
    except (OSError, KeyError, TypeError, ValueError) as exc:
        print("未通过截图核验", exc if isinstance(exc, ValueError) else type(exc).__name__, file=sys.stderr)
        return 1
    print("截图哈希、尺寸、差异数、范围、比例和最大通道差一致。")
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
