import discord
from discord.ext import commands
import json
import os

TOKEN = os.getenv("TOKEN")
LOG_CHANNEL_ID = 1484998613103804668
STATUS_CHANNEL_ID = 1484998518190899332   # 대여현황 채널 ID

DATA_FILE = "data.json"
AUTO_DELETE_SECONDS = 10

# 카테고리별 아이템과 총 재고
ITEM_CATEGORIES = {
    "도끼": {
        "{벚꽃}원콕도끼 (각성)": 1,
        "{토르}원콕도끼 (각성)": 1,
    },
    "곡괭이": {
        "마그마무한곡괭이 (각성)": 1,
        "마그마무한곡괭이": 1,
    },
    "괭이": {
        "{벚꽃} 수확 괭이 (각성)": 1,
    },
    "도구": {
        "유리부수는망치": 3,
        "트랙터 3x3 괭이": 1,
        "얼음물": 2,
    },
    "부츠": {
        "추천신속부츠3강": 3,
        "추천신속부츠1강": 1,
    },
    "가방": {
        "다이아가방": 5,
        "황금가방": 4,
        "강철가방": 12,
        "나무가방": 3,
    },
}

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


def load_data():
    if not os.path.exists(DATA_FILE):
        return {"rentals": []}

    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    if "rentals" not in data:
        data["rentals"] = []

    return data


def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_total_stock(category, item_name):
    return ITEM_CATEGORIES[category][item_name]


def get_rented_count(data, category, item_name):
    total = 0
    for rental in data["rentals"]:
        rental_category = rental.get("category")
        rental_item_name = rental.get("item_name")
        rental_status = rental.get("status")
        rental_quantity = rental.get("quantity", 0)

        if (
            rental_category == category
            and rental_item_name == item_name
            and rental_status == "대여중"
        ):
            total += rental_quantity
    return total


def get_remaining_stock(data, category, item_name):
    return get_total_stock(category, item_name) - get_rented_count(data, category, item_name)


def format_rental_message(item_name, quantity, category, user_name, status_text):
    status_emoji = "📊" if status_text == "대여중" else "✅"
    return (
        f"📦 대여: {item_name} {quantity}개\n"
        f"📁 분류: {category}\n"
        f"👤 대여자: {user_name}\n"
        f"{status_emoji} 상태: {status_text}"
    )


async def update_status_message():
    channel = bot.get_channel(STATUS_CHANNEL_ID)
    if channel is None:
        return

    data = load_data()
    active = [r for r in data["rentals"] if r.get("status") == "대여중"]

    if not active:
        content = "📊 **현재 대여중 목록**\n\n현재 대여중인 아이템이 없어."
    else:
        lines = ["📊 **현재 대여중 목록**", ""]
        for rental in active:
            lines.append(f"📦 {rental.get('item_name')} {rental.get('quantity', 0)}개")
            lines.append(f"📁 분류: {rental.get('category', '미분류')}")
            lines.append(f"👤 대여자: {rental.get('user_name', '알 수 없음')}")
            lines.append("")

        content = "\n".join(lines)

    status_message_id = data.get("status_message_id")

    if status_message_id:
        try:
            msg = await channel.fetch_message(status_message_id)
            await msg.edit(content=content)
            return
        except discord.NotFound:
            pass
        except discord.Forbidden:
            return
        except discord.HTTPException:
            return

    try:
        msg = await channel.send(content)
        data["status_message_id"] = msg.id
        save_data(data)
    except discord.Forbidden:
        pass
    except discord.HTTPException:
        pass


class QuantityModal(discord.ui.Modal, title="대여 수량 입력"):
    quantity = discord.ui.TextInput(
        label="수량",
        placeholder="예: 1",
        required=True,
        max_length=10
    )

    def __init__(self, category_name: str, item_name: str):
        super().__init__()
        self.category_name = category_name
        self.item_name = item_name

    async def on_submit(self, interaction: discord.Interaction):
        data = load_data()

        try:
            qty = int(str(self.quantity.value).replace("개", "").strip())
        except ValueError:
            await interaction.response.send_message(
                "수량은 숫자로만 입력해줘. 예: 1 또는 3",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        if qty <= 0:
            await interaction.response.send_message(
                "수량은 1 이상이어야 해.",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        remaining = get_remaining_stock(data, self.category_name, self.item_name)
        if qty > remaining:
            await interaction.response.send_message(
                f"남은 수량보다 많이 대여할 수 없어. 현재 남은 수량: {remaining}개",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        log_channel = bot.get_channel(LOG_CHANNEL_ID)
        if log_channel is None:
            await interaction.response.send_message(
                "대여기록 채널을 찾지 못했어. 채널 ID를 다시 확인해줘.",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        rental_text = format_rental_message(
            self.item_name,
            qty,
            self.category_name,
            interaction.user.display_name,
            "대여중"
        )

        msg = await log_channel.send(rental_text)

        data["rentals"].append({
            "user_id": interaction.user.id,
            "user_name": interaction.user.display_name,
            "category": self.category_name,
            "item_name": self.item_name,
            "quantity": qty,
            "status": "대여중",
            "message_id": msg.id,
            "channel_id": log_channel.id
        })
        save_data(data)

        await update_status_message()

        remain_after = get_remaining_stock(load_data(), self.category_name, self.item_name)

        await interaction.response.send_message(
            f"대여 기록 완료! 남은 수량: {remain_after}개",
            ephemeral=True,
            delete_after=AUTO_DELETE_SECONDS
        )


class ItemSelect(discord.ui.Select):
    def __init__(self, category_name: str):
        self.category_name = category_name
        data = load_data()

        options = []
        for item_name in ITEM_CATEGORIES[category_name]:
            remaining = get_remaining_stock(data, category_name, item_name)
            if remaining > 0:
                label = f"{item_name} (남은 {remaining}개)"
                options.append(
                    discord.SelectOption(
                        label=label[:100],
                        value=item_name
                    )
                )

        if not options:
            options = [discord.SelectOption(label="대여 가능한 아이템 없음", value="NONE")]

        super().__init__(
            placeholder=f"{category_name} 아이템 선택",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        selected_item = self.values[0]

        if selected_item == "NONE":
            await interaction.response.send_message(
                "현재 대여 가능한 아이템이 없어.",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        await interaction.response.send_modal(
            QuantityModal(self.category_name, selected_item)
        )


class ItemSelectView(discord.ui.View):
    def __init__(self, category_name: str):
        super().__init__(timeout=30)
        self.add_item(ItemSelect(category_name))


class CategorySelect(discord.ui.Select):
    def __init__(self):
        options = [
            discord.SelectOption(label=category, value=category)
            for category in ITEM_CATEGORIES.keys()
        ]

        super().__init__(
            placeholder="대여할 분류 선택",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        selected_category = self.values[0]
        await interaction.response.send_message(
            f"**{selected_category}** 분류의 아이템을 골라줘.",
            view=ItemSelectView(selected_category),
            ephemeral=True,
            delete_after=AUTO_DELETE_SECONDS
        )


class CategorySelectView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=30)
        self.add_item(CategorySelect())


class ReturnSelect(discord.ui.Select):
    def __init__(self, user_rentals):
        self.user_rentals = user_rentals

        options = []
        for idx, rental in enumerate(user_rentals):
            label = f"[{rental.get('category', '미분류')}] {rental.get('item_name')} {rental.get('quantity', 0)}개"
            options.append(
                discord.SelectOption(
                    label=label[:100],
                    value=str(idx)
                )
            )

        super().__init__(
            placeholder="반납할 아이템 선택",
            min_values=1,
            max_values=1,
            options=options
        )

    async def callback(self, interaction: discord.Interaction):
        selected_index = int(self.values[0])
        selected_rental = self.user_rentals[selected_index]
        data = load_data()

        channel = bot.get_channel(selected_rental["channel_id"])
        if channel is None:
            await interaction.response.send_message(
                "기록된 채널을 찾지 못했어.",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        try:
            msg = await channel.fetch_message(selected_rental["message_id"])
        except discord.NotFound:
            await interaction.response.send_message(
                "기존 기록 메시지를 찾지 못했어.",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        new_text = format_rental_message(
            selected_rental["item_name"],
            selected_rental["quantity"],
            selected_rental["category"],
            selected_rental["user_name"],
            "반납완료"
        )

        await msg.edit(content=new_text)

        for rental in data["rentals"]:
            if rental.get("message_id") == selected_rental["message_id"]:
                rental["status"] = "반납완료"

        save_data(data)
        await update_status_message()

        remaining = get_remaining_stock(load_data(), selected_rental["category"], selected_rental["item_name"])

        await interaction.response.send_message(
            f"반납 처리 완료! 현재 남은 수량: {remaining}개",
            ephemeral=True,
            delete_after=AUTO_DELETE_SECONDS
        )


class ReturnView(discord.ui.View):
    def __init__(self, user_rentals):
        super().__init__(timeout=30)
        self.add_item(ReturnSelect(user_rentals))


class RentalView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=180)

    @discord.ui.button(label="대여", style=discord.ButtonStyle.primary)
    async def borrow(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_message(
            "대여할 분류를 먼저 골라줘.",
            view=CategorySelectView(),
            ephemeral=True,
            delete_after=AUTO_DELETE_SECONDS
        )

    @discord.ui.button(label="반납", style=discord.ButtonStyle.success)
    async def return_item(self, interaction: discord.Interaction, button: discord.ui.Button):
        data = load_data()
        user_rentals = [
            rental for rental in data["rentals"]
            if rental.get("user_id") == interaction.user.id and rental.get("status") == "대여중"
        ]

        if not user_rentals:
            await interaction.response.send_message(
                "현재 네가 대여 중인 아이템이 없어.",
                ephemeral=True,
                delete_after=AUTO_DELETE_SECONDS
            )
            return

        await interaction.response.send_message(
            "반납할 아이템을 선택해줘.",
            view=ReturnView(user_rentals),
            ephemeral=True,
            delete_after=AUTO_DELETE_SECONDS
        )


@bot.event
async def on_ready():
    print(f"로그인됨: {bot.user}")
    await update_status_message()


@bot.command()
async def 패널(ctx):
    await ctx.send(
        "📦 공용도구 대여/반납 시스템\n\n버튼을 눌러 사용하세요!",
        view=RentalView()
    )
    await update_status_message()


@bot.command()
async def 현황갱신(ctx):
    await update_status_message()
    await ctx.send("대여현황 메시지를 갱신했어.", delete_after=5)


bot.run(TOKEN)