"""生成企业级脏数据集：客户信息CSV、考勤Excel、订单JSON、扫描件图片。"""
import csv
import json
import os
import random
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd

OUTPUT_DIR = Path(os.getenv("CLEANING_INPUT_DIR", "E:/DataAgent/runtime/inputs"))
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

# ============================================================
# 1. 客户信息 CSV — 60行，15种数据质量问题
# ============================================================
CUSTOMER_HEADER = [
    "customer_id", "name", "gender", "birth_date", "phone", "email",
    "id_card", "address", "city", "company", "job_title", "annual_income",
    "source", "register_date", "notes",
]

RAW_CUSTOMERS = [
    # row format: [customer_id, name, gender, birth_date, phone, email, id_card, address, city, company, job_title, annual_income, source, register_date, notes]
    ["C0001", "张三", "男", "1990-03-15", "13800138001", "zhangsan@email.com", "110101199003150011", "北京市朝阳区建国路88号", "北京", "字节跳动", "高级工程师", "450000", "官网", "2024-01-15", ""],
    ["C0002", "李四", "女", "1988-07-22", "+8613900139002", "lisi@email.com", "310101198807220022", "上海市浦东新区陆家嘴环路100号", "上海", "阿里巴巴", "产品经理", "380000", "地推", "2024/02/28", ""],
    ["C0003", "王五", "男", "", "0086-13700137003", "wangwu@email", "440101199205010033", "广州市天河区天河路200号", "广州", "腾讯", "数据分析师", "  420000 ", "官网", "01-15-2024", "VIP客户"],
    ["C0004", "赵六", "女", "1995-11-08", "13600136004", "zhaoliu@company.com", "  510101199511080044  ", "成都市高新区天府大道300号", "成都", "华为", "HR经理", "350000", "转介绍", "2024.03.01", ""],
    ["C0005", "孙七", "男", "1992-06-30", " 13800138001 ", "SUNQI@email.com", "320101199206300055", "南京市鼓楼区中山路50号", "南京", "小米", "", "290000", "官网", "2024-03-05", "重复手机号"  ],
    ["C0006", "张三", "", "1990-03-15", "13800138001", "zhangsan@email.com", "110101199003150011", "北京市朝阳区建国路88号", "北京", "字节跳动", "高级工程师", "450000", "官网", "2024-01-15", "完全重复行"  ],
    ["C0007", "周八", "男", "2000-13-45", "12345678901", "zhouba@@email.com", "", "武汉市武昌区珞喻路100号", "武汉", "斗鱼", "研发工程师", "220000", "校招", "2024-04-10", "无效日期+无身份证"  ],
    ["C0008", "", "女", "1993-09-18", "008613900139008", "wujiu@email.com", "330101199309180077", "", "杭州", "网易", "UI设计师", "310000", "官网", "2024-05-20", "姓名为空+地址为空"  ],
    ["C0009", "郑十", "未知", "1985-12-01", "13900139009", "zhengshi@email.com", "350101198512010088", "长沙市岳麓区麓谷大道500号", "长沙", "三一重工", "机械工程师", "  ABC  ", "地推", "2024年6月1日", "性别未知+收入非数字"  ],
    ["C0010", " 钱十一 ", "男", "1978-02-28", "+86-138-0013-8010", " qian11@email.com ", "370101197802280099", "济南市历下区泉城路20号  ", "济南", "浪潮", "架构师", "560000", "转介绍", "2024-07-01", "姓名手机前后空格"  ],
    ["C0011", "刘十二", "女", "1998-08-08", "86-13700137011", "liu12@test.org", "410101199808080100", "郑州市金水区花园路30号", "郑州", None, "测试工程师", "180000", "校招", "2024-07-15", "公司为空"  ],
    ["C0012", "陈十三", "M", "1991-04-20", "+852-6123-4567", "chen13@gmail.com", "440305199104200011", "深圳市南山区科技园南路", "深圳", "大疆", "算法工程师", "520000", "猎头", "2024/08/01", "英文性别+香港手机"  ],
    ["C0013", "黄十四", "女", "1987-11-11", " 86137001370013 ", "huang14@email.com", "", "南宁市青秀区民族大道100号", "南宁", "广西建工", "项目经理", "270000", "官网", "2024-08-20", "手机号带空格无身份证"  ],
    ["C0014", "", "男", "1996-06-16", "13700137014", "missing@", "510101199606160012", "重庆市渝中区解放碑步行街", "重庆", "长安汽车", "销售经理", "240000", "转介绍", "2024-09-01", "姓名为空+邮箱不完整"  ],
    ["C0015", "林十五", "女", "", "+86 139 0013 9015", "lin15@email.com", "350101199312250013", "福州市鼓楼区五四路50号", "福州", "星网锐捷", "", "210000", "官网", "2024-09-15", "出生日期为空+职位为空"  ],
    ["C0016", "何十六", "男", "1994-01-30", "13900139016", "he16@gmail.com", "210101199401300014", "苏州市工业园区金鸡湖大道100号", "苏州", "微软", "SDE II", "  480000 ", "猎头", "2024/10/10", "英文职位"  ],
    ["C0017", "吕十七", "女", "1990-05-05", "13800138017", "lv17@email.com", "120101199005050015", "天津市和平区南京路200号", "天津", "联想", "运维工程师", "310000", "官网", "2024-10-25", ""],
    ["C0018", "施十八", "男", "2001-02-30", "null", "shi18@email.com", "610101199911110016", "西安市雁塔区长安路300号", "西安", "中兴", "应届生", "120000", "校招", "2024-11-01", "无效日期+手机null"  ],
    ["C0019", "张十九", "女", "1997-07-07", "13900139019", "zhang19@email.com", "220101199707070017", "长春市朝阳区人民大街50号", "长春", "一汽", "会计", "250000", "   ", "2024-11-20", "来源渠道为空"  ],
    ["C0020", "李二十", "男", "1986-03-12", "+86-13900139020", "li20@email.com;li20_backup@email.com", "430101198603120018", "合肥市蜀山区黄山路100号", "合肥", "科大讯飞", "CTO", "1200000", "转介绍", "2024/12/01", "邮箱含分号+高收入"  ],
]

# Add some more rows with programmatic variations
EXTRA_CUSTOMERS = []
for i in range(21, 51):
    g = random.choice(["男", "女"])
    last_name = random.choice("赵钱孙李周吴郑王冯陈褚卫蒋沈韩杨朱秦尤许")
    first_name = random.choice("伟芳秀英勇军强敏杰涛明文静丽华")
    name = f"{last_name}{first_name}"
    phone_raw = f"1{random.randint(30,99):02d}{random.randint(10000000,99999999):08d}"
    phone_variants = [
        phone_raw,
        f"+86{phone_raw}",
        f"0086{phone_raw}",
        f"86-{phone_raw[:3]}-{phone_raw[3:7]}-{phone_raw[7:]}",
        f" {phone_raw} ",
        "",
    ]
    email_variants = [
        f"{name.lower()}{random.randint(1,999)}@email.com",
        f"{name.lower()}{random.randint(1,999)}@gmail.com",
        f"{name.lower()}@email",
        f" {name.lower()}@email.com ",
        "",
    ]
    date_variants = [
        f"199{random.randint(0,9)}-{random.randint(1,12):02d}-{random.randint(1,28):02d}",
        f"199{random.randint(0,9)}/{random.randint(1,12):02d}/{random.randint(1,28):02d}",
        "",
    ]
    income_variants = [
        str(random.randint(100, 800) * 1000),
        f"  {random.randint(100, 800) * 1000}  ",
        "N/A",
    ]
    company = random.choice(["字节跳动", "阿里巴巴", "腾讯", "华为", "小米", "美团", "滴滴", "京东", "拼多多", "百度", ""])
    city = random.choice(["北京", "上海", "广州", "深圳", "杭州", "成都", "武汉", "南京", "西安", "长沙"])

    EXTRA_CUSTOMERS.append([
        f"C{i:04d}",
        name if random.random() > 0.05 else "",
        g if random.random() > 0.03 else "",
        random.choice(date_variants),
        random.choice(phone_variants),
        random.choice(email_variants),
        f"{random.randint(11,65):02d}{random.randint(1,99):02d}{random.randint(1,28):02d}{random.randint(1900,2020):04d}{random.randint(1000,9999):04d}" if random.random() > 0.08 else "",
        f"{city}{random.choice(['区','县','市'])}{random.choice(['中山路','人民路','解放路','建设路','和平路'])}{random.randint(1,500)}号" if random.random() > 0.05 else "",
        city,
        company,
        random.choice(["工程师", "经理", "主管", "专员", "设计师", "分析师", ""]),
        random.choice(income_variants),
        random.choice(["官网", "地推", "转介绍", "校招", "猎头", ""]),
        random.choice(date_variants),
        "",
    ])

ALL_CUSTOMERS = RAW_CUSTOMERS + EXTRA_CUSTOMERS

# Write CSV
csv_path = OUTPUT_DIR / "enterprise_customers_dirty.csv"
with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
    writer = csv.writer(f)
    writer.writerow(CUSTOMER_HEADER)
    writer.writerows(ALL_CUSTOMERS)
print(f"[1/4] 客户信息CSV: {csv_path} ({len(ALL_CUSTOMERS)} rows, {len(CUSTOMER_HEADER)} columns)")

# ============================================================
# 2. 员工考勤 Excel (多Sheet + 脏数据)
# ============================================================
dates_2024_07 = pd.date_range("2024-07-01", "2024-07-31")
employees_attendance = []
for emp_id in range(1, 31):
    dept = random.choice(["技术部", "产品部", "市场部", "HR", "财务部", "运维部"])
    base_time_in = random.choice(["08:50", "09:00", "09:05", "09:15", "09:30", "09:45", "10:00", "", "忘打卡"])
    base_time_out = random.choice(["18:00", "18:10", "18:30", "19:00", "19:30", "20:00", "21:00", "", "忘打卡"])
    for d in dates_2024_07:
        if d.dayofweek >= 5:  # weekend
            if random.random() < 0.15:
                employees_attendance.append({
                    "employee_id": f"EMP{emp_id:04d}",
                    "department": dept,
                    "date": d.strftime("%Y-%m-%d"),
                    "time_in": random.choice(["09:30", "10:00", ""]),
                    "time_out": random.choice(["17:00", "18:00", ""]),
                    "status": "加班",
                    "remark": "",
                })
            continue

        status = random.choices(["正常", "迟到", "早退", "请假", "出差", ""], weights=[70, 10, 5, 8, 5, 2])[0]
        if status == "迟到":
            time_in = random.choice(["09:15", "09:30", "09:45", "10:00", "10:30"])
        elif status == "早退":
            time_in = base_time_in
            time_out = random.choice(["16:00", "16:30", "17:00", "17:30"])
        elif status == "请假":
            time_in = ""
            time_out = ""
        else:
            time_in = base_time_in
            time_out = base_time_out

        # Intentionally introduce some dirty values
        if random.random() < 0.05:
            time_in = random.choice(["N/A", " ", "09:XX", "9:00"])
        if random.random() < 0.05:
            time_out = random.choice(["missing", "", "18:XX"])

        employees_attendance.append({
            "employee_id": f"EMP{emp_id:04d}",
            "department": random.choice([dept, "", dept.lower()]) if random.random() < 0.05 else dept,
            "date": d.strftime("%Y-%m-%d") if random.random() > 0.03 else random.choice([d.strftime("%Y/%m/%d"), d.strftime("%m-%d-%Y")]),
            "time_in": time_in,
            "time_out": time_out,
            "status": status,
            "remark": random.choice(["", "交通拥堵", "身体不适", "会议延迟"]) if status in ("迟到", "请假") else "",
        })

df_attendance = pd.DataFrame(employees_attendance)

# Sheet 2: Employee info lookup
employees_info = []
for emp_id in range(1, 31):
    employees_info.append({
        "employee_id": f"EMP{emp_id:04d}",
        "name": f"{random.choice('赵钱孙李周吴郑王')}{random.choice('明华伟芳')}",
        "department": random.choice(["技术部", "产品部", "市场部", "HR", "财务部", "运维部"]),
        "hire_date": random.choice(["2020-03-15", "2021/07/01", "2019-12-01", "2022.06.15", "2023年1月4日"]),
        "phone": f"1{random.randint(30,99):02d}{random.randint(10000000,99999999):08d}",
        "emergency_contact": f"1{random.randint(30,99):02d}{random.randint(10000000,99999999):08d}" if random.random() > 0.1 else "",
    })
df_emp_info = pd.DataFrame(employees_info)

excel_path = OUTPUT_DIR / "enterprise_attendance_dirty.xlsx"
with pd.ExcelWriter(excel_path, engine="openpyxl") as writer:
    df_attendance.to_excel(writer, sheet_name="考勤明细", index=False)
    df_emp_info.to_excel(writer, sheet_name="员工信息", index=False)

    # Sheet 3: 月度汇总（含合并单元格效果的空格）
    summary_data = []
    for dept_name in ["技术部", "产品部", "市场部", "HR", "财务部", "运维部"]:
        dept_df = df_attendance[df_attendance["department"] == dept_name]
        summary_data.append({
            "部门": dept_name,
            "总人次": len(dept_df),
            "正常出勤": int((dept_df["status"] == "正常").sum()),
            "迟到人次": int((dept_df["status"] == "迟到").sum()),
            "请假人次": int((dept_df["status"] == "请假").sum()),
            "出勤率": f"{(dept_df['status'] == '正常').sum() / max(len(dept_df), 1) * 100:.1f}%",
            "备注": "",
        })
    df_summary = pd.DataFrame(summary_data)
    # Add a blank header row for merged-cell simulation
    df_summary.to_excel(writer, sheet_name="月度汇总", index=False, startrow=2)

print(f"[2/4] 员工考勤Excel: {excel_path} (3 sheets)")

# ============================================================
# 3. 订单 JSON (嵌套结构 + 类型脏数据)
# ============================================================
orders = []
for i in range(1, 41):
    order_date = date(2024, random.randint(1, 12), random.randint(1, 28))
    items = []
    for j in range(random.randint(1, 5)):
        qty = random.randint(1, 10)
        price = random.choice([99.00, 199.00, 299.00, 599.00, 1299.00, "199.00", None, "面议"])
        items.append({
            "sku": f"SKU-{random.randint(10000, 99999)}",
            "product_name": random.choice([
                "机械键盘K8 Pro", "无线鼠标M3", "4K显示器27寸", "人体工学椅Pro",
                "降噪耳机X5", "USB-C扩展坞", "笔记本支架", "机械键盘", "",
            ]),
            "quantity": qty if random.random() > 0.05 else "  3  ",
            "unit_price": price,
            "subtotal": round(qty * (float(price) if isinstance(price, (int, float)) else 0), 2) if isinstance(price, (int, float)) else "N/A",
        })
    total = sum(item["subtotal"] for item in items if isinstance(item["subtotal"], (int, float)))
    order = {
        "order_id": f"ORD-{order_date.strftime('%Y%m%d')}-{i:04d}",
        "customer_id": f"C{random.randint(1, 50):04d}",
        "order_date": order_date.isoformat() if random.random() > 0.05 else order_date.strftime("%Y/%m/%d"),
        "status": random.choice(["已发货", "待付款", "已完成", "已取消", " 处理中 ", "异常"]),
        "shipping_address": {
            "province": random.choice(["北京市", "上海市", "广东省", "浙江省", "四川省", ""]),
            "city": random.choice(["北京", "上海", "广州", "杭州", "成都", ""]),
            "detail": f"{random.choice(['中山路','人民路','解放路'])}{random.randint(1,500)}号",
            "zipcode": random.choice(["100000", "200000", "510000", "", "ABC"]),
        },
        "items": items,
        "total_amount": round(total, 2),
        "payment_method": random.choice(["微信支付", "支付宝", "银行转账", "货到付款", ""]),
        "notes": random.choice(["", "加急", "送礼包装", "发票抬头: XX科技有限公司", ""]),
    }
    orders.append(order)

json_path = OUTPUT_DIR / "enterprise_orders_dirty.json"
with open(json_path, "w", encoding="utf-8") as f:
    json.dump({"orders": orders, "export_time": datetime.now().isoformat(), "total_count": len(orders)}, f, ensure_ascii=False, indent=2)
print(f"[3/4] 订单JSON: {json_path} ({len(orders)} orders)")

# ============================================================
# 4. 扫描件/发票图片 (OCR源)
# ============================================================
try:
    from PIL import Image, ImageDraw, ImageFont

    def create_invoice_image(filename, title, lines, width=800, height=500):
        img = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(img)

        # Try to use a CJK font
        font_paths = [
            "C:/Windows/Fonts/simsun.ttc",
            "C:/Windows/Fonts/msyh.ttc",
            "C:/Windows/Fonts/simhei.ttf",
            "C:/Windows/Fonts/mingliu.ttc",
        ]
        font_large = None
        font_normal = None
        for fp in font_paths:
            if os.path.exists(fp):
                try:
                    font_large = ImageFont.truetype(fp, 28)
                    font_normal = ImageFont.truetype(fp, 18)
                    break
                except Exception:
                    continue

        if font_normal is None:
            font_large = ImageFont.load_default()
            font_normal = ImageFont.load_default()

        # Header
        draw.rectangle([0, 0, width, 60], fill="#1a1a2e")
        draw.text((20, 15), title, fill="white", font=font_large)

        # Separator
        draw.line([(20, 70), (width - 20, 70)], fill="#cccccc", width=1)

        # Content
        y = 85
        for label, value in lines:
            draw.text((30, y), f"{label}:", fill="#333333", font=font_normal)
            draw.text((180, y), str(value), fill="#000000", font=font_normal)
            y += 32
            if y > height - 50:
                break

        # Footer
        draw.rectangle([0, height - 40, width, height], fill="#f5f5f5")
        draw.text((20, height - 30), f"生成日期: {date.today().isoformat()} | 仅供测试使用", fill="#999999", font=font_normal)

        img.save(str(OUTPUT_DIR / filename))
        print(f"    -> {filename}")

    # 增值税发票
    create_invoice_image(
        "invoice_vat_sample.png",
        "增值税普通发票",
        [
            ("发票代码", "044001900111"),
            ("发票号码", "88945632"),
            ("开票日期", "2024年08月15日"),
            ("购方名称", "上海字节跳动科技有限公司"),
            ("购方税号", "91310115MA1K3B1W4Y"),
            ("货物名称", "服务器设备采购"),
            ("规格型号", "Dell R750xs"),
            ("数量", "  5  台"),
            ("单价", "¥  85,000.00"),
            ("金额（大写）", "肆拾贰万伍仟元整"),
            ("金额（小写）", "¥425,000.00"),
            ("税率", "13%"),
            ("税额", "¥55,250.00"),
            ("价税合计", "¥480,250.00"),
            ("销方名称", "北京神州数码有限公司"),
            ("销方税号", "91110108710921000A"),
        ],
    )

    # 员工入职登记表
    create_invoice_image(
        "employee_form_sample.png",
        "员工入职登记表",
        [
            ("姓名", "  张三丰  "),
            ("性别", "男"),
            ("出生日期", "1992年06月15日"),
            ("身份证号", "  350102199206150019  "),
            ("手机号码", "+86-138-0013-8001"),
            ("电子邮箱", "zhangsf@email.com"),
            ("毕业院校", "清华大学"),
            ("学历", "硕士研究生"),
            ("专业", "计算机科学与技术"),
            ("入职部门", "技术部"),
            ("岗位", "高级算法工程师"),
            ("入职日期", "2024年09月01日"),
            ("薪资等级", "T9"),
            ("月薪（税前）", "¥ 68,000.00"),
            ("紧急联系人", "李四"),
            ("紧急联系电话", "+86 139 0013 9002"),
        ],
    )

    # 采购订单扫描件
    create_invoice_image(
        "purchase_order_sample.png",
        "采购订单 PO-2024-0892",
        [
            ("供应商", "深圳市华为技术有限公司"),
            ("供应商编码", "SUP-000523"),
            ("采购员", "王小明"),
            ("下单日期", "2024-07-22"),
            ("交货日期", "2024-08-15"),
            ("付款条款", "货到30天付款"),
            ("物料编码", "MAT-88642"),
            ("物料描述", "企业级交换机 S6730-H48X6C"),
            ("订购数量", "  10  "),
            ("单位", "台"),
            ("单价", "¥ 35,600.00"),
            ("总金额", "¥  356,000.00"),
            ("收货地址", "北京市海淀区中关村软件园A座3层"),
            ("备注", "  加急订单 - 新机房建设  "),
        ],
    )

    print(f"[4/4] OCR扫描件图片: 3 files in {OUTPUT_DIR}")
except ImportError:
    print("[4/4] PIL not installed, skipping image generation. Install with: pip install Pillow")
except Exception as exc:
    print(f"[4/4] Image generation error: {exc}")

print(f"\nDone! All files in {OUTPUT_DIR}")
