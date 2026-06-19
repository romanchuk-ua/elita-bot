import discord
from discord.ext import commands
from discord import app_commands
import random
import json
import os
import asyncio
import time
from datetime import datetime, timezone

TOKEN = "MTUxNzI5NDc3MDEyMzQ0NDMwNQ.GBAYKN.iC_sKemw7bjBIgx__zXdN3QYrNCqTr2uPWEXtY"
GUILD_ID = 1511797555221106728
CHANNEL_ID = 1517293727553556561
LOG_CHANNEL_ID = 1517302967999533327
DATA_FILE = "economy_data.json"

active_tickets = {}

class EconomyBot(discord.Client):
    def __init__(self, *, intents: discord.Intents):
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        guild = discord.Object(id=GUILD_ID)
        self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)

intents = discord.Intents.default()
intents.message_content = True

client = EconomyBot(intents=intents)

def load_data():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"server_config": {"ticket_count": 0, "tickets": {}}}

def save_data(data):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4)

users_data = load_data()
if "server_config" not in users_data:
    users_data["server_config"] = {"ticket_count": 0, "tickets": {}}
if "tickets" not in users_data["server_config"]:
    users_data["server_config"]["tickets"] = {}

def get_random_deposit():
    choice = random.choices(["low", "medium", "high", "jackpot"], weights=[60, 25, 10, 5], k=1)[0]
    if choice == "low": return random.randint(100_000, 500_000)
    elif choice == "medium": return random.randint(500_001, 1_000_000)
    elif choice == "high": return random.randint(1_000_001, 2_500_000)
    else: return random.randint(2_500_001, 5_000_000)

def init_user(user_id):
    if user_id not in users_data:
        users_data[user_id] = {"balance": 0, "dep_count": 0, "last_dep": 0, "withdrawn_amount": 0}
    if "withdrawn_amount" not in users_data[user_id]:
        users_data[user_id]["withdrawn_amount"] = 0

async def delete_channel_later(channel: discord.TextChannel, delay: int):
    await asyncio.sleep(delay)
    try:
        await channel.delete()
    except discord.NotFound:
        pass
    except Exception as e:
        print(f"Помилка при видаленні каналу: {e}")

def is_ticket_owner(channel_id, user_id):
    if channel_id not in active_tickets:
        return False
    return active_tickets[channel_id]["id"] == user_id

def process_withdrawal(channel_id_str):
    if channel_id_str in users_data["server_config"]["tickets"]:
        ticket_info = users_data["server_config"]["tickets"][channel_id_str]
        if ticket_info.get("processed", False):
            return
        
        u_id = ticket_info["user_id"]
        amount = ticket_info["amount"]
        
        if u_id in users_data:
            users_data[u_id]["balance"] -= amount
            if users_data[u_id]["balance"] < 0:
                users_data[u_id]["balance"] = 0
            
            users_data[u_id]["withdrawn_amount"] = users_data[u_id].get("withdrawn_amount", 0) + amount
            
        users_data["server_config"]["tickets"][channel_id_str]["processed"] = True
        save_data(users_data)

class AppealModal(discord.ui.Modal, title='Апеляція'):
    def __init__(self, admin_name: str):
        super().__init__()
        self.admin_name = admin_name

    reason = discord.ui.TextInput(
        label='Що у вас трапилося?',
        placeholder='Опишіть вашу проблему детально...',
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000
    )

    async def on_submit(self, interaction: discord.Interaction):
        log_channel = interaction.guild.get_channel(LOG_CHANNEL_ID)
        
        if log_channel:
            embed_log = discord.Embed(
                title="🚨 Нова Апеляція | Скарги на адміністрацію", 
                color=discord.Color.red(), 
                timestamp=discord.utils.utcnow()
            )
            embed_log.add_field(name="👤 Гравець:", value=interaction.user.display_name, inline=True)
            embed_log.add_field(name="👨‍💻 Адміністратор:", value=self.admin_name, inline=True)
            embed_log.add_field(name="💬 Суть апеляції:", value=f"```\n{self.reason.value}\n```", inline=False)
            embed_log.set_footer(text="Заявка очікує розгляду старшою адміністрацією")
            
            await log_channel.send(embed=embed_log)

        embed_reply = discord.Embed(
            description="✅ **Дякуємо, ми з вами незабаром зв'яжемося.**\n⏳ Цей канал незабаром буде видалено (через 10 хвилин).",
            color=discord.Color.orange()
        )
        embed_reply.set_footer(text="Вашу заявку незабаром розгляне старша адміністрація та надасть вам відповідь у приватні повідомлення!")
        
        await interaction.response.send_message(embed=embed_reply)
        client.loop.create_task(delete_channel_later(interaction.channel, 600))

class CloseTicketView(discord.ui.View):
    def __init__(self, admin_name: str):
        super().__init__(timeout=None)
        self.admin_name = admin_name

    @discord.ui.button(label="Добре!", style=discord.ButtonStyle.green, emoji="✅")
    async def ok_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        
        embed = discord.Embed(
            description="⏳ Цей канал буде видалено через **10 секунд**.",
            color=discord.Color.red()
        )
        await interaction.channel.send(embed=embed)
        client.loop.create_task(delete_channel_later(interaction.channel, 10))

    @discord.ui.button(label="Апеляція!", style=discord.ButtonStyle.red, emoji="🚨")
    async def appeal_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        admin_data = active_tickets.get(interaction.channel.id)
        took_admin = admin_data["name"] if admin_data else self.admin_name
        await interaction.response.send_modal(AppealModal(took_admin))

class DidYouReceiveView(discord.ui.View):
    def __init__(self, admin_name: str):
        super().__init__(timeout=None)
        self.admin_name = admin_name

    @discord.ui.button(label="Так", style=discord.ButtonStyle.green, emoji="✅")
    async def btn_yes(self, interaction: discord.Interaction, button: discord.ui.Button):
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        
        process_withdrawal(str(interaction.channel.id))
        
        embed = discord.Embed(
            title="🔒 Заявку закрито",
            description=f"Адміністратор **{self.admin_name}** закрив заявку!\n\n⏳ Цей канал буде видалено через 10 хвилин.",
            color=discord.Color.red()
        )
        view = CloseTicketView(self.admin_name)
        await interaction.channel.send(embed=embed, view=view)
        client.loop.create_task(delete_channel_later(interaction.channel, 600))

    @discord.ui.button(label="Ні", style=discord.ButtonStyle.red, emoji="❌")
    async def btn_no(self, interaction: discord.Interaction, button: discord.ui.Button):
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        
        process_withdrawal(str(interaction.channel.id))
        
        embed1 = discord.Embed(
            title="🔒 Заявку закрито",
            description=f"Адміністратор **{self.admin_name}** закрив заявку!\n\n⏳ Цей канал буде видалено через 10 хвилин.",
            color=discord.Color.red()
        )
        embed2 = discord.Embed(
            description="⚠️ **Увага!** Оскільки ви не отримали валюту, натисніть на кнопку **Апеляція** нижче та подайте скаргу. Незабаром з вами зв'яжеться старша адміністрація.",
            color=discord.Color.orange()
        )
        view = CloseTicketView(self.admin_name)
        await interaction.channel.send(embeds=[embed1, embed2], view=view)
        client.loop.create_task(delete_channel_later(interaction.channel, 600))

class ReviewModal(discord.ui.Modal, title='Оцінка роботи адміністрації'):
    def __init__(self, admin_name: str, channel_created_at: datetime):
        super().__init__()
        self.admin_name = admin_name
        self.channel_created_at = channel_created_at

    rating = discord.ui.TextInput(
        label='Оцініть роботу від 1 до 5',
        placeholder='Введіть число (1, 2, 3, 4 або 5)...',
        min_length=1,
        max_length=1,
        required=True
    )
    
    feedback = discord.ui.TextInput(
        label='Ваш коментар щодо роботи',
        placeholder='Опишіть швидкість, ввічливість, загальні враження...',
        style=discord.TextStyle.paragraph,
        required=True,
        max_length=1000
    )

    async def on_submit(self, interaction: discord.Interaction):
        try:
            stars_num = int(self.rating.value)
            if stars_num < 1: stars_num = 1
            if stars_num > 5: stars_num = 5
        except ValueError:
            stars_num = 5
            
        stars_str = "⭐" * stars_num
        
        now = discord.utils.utcnow()
        duration = now - self.channel_created_at
        minutes, seconds = divmod(int(duration.total_seconds()), 60)
        time_str = f"{minutes} хв. {seconds} сек."

        log_channel = interaction.guild.get_channel(LOG_CHANNEL_ID)
        if log_channel:
            embed = discord.Embed(title="📝 Відгук про видачу валюти", color=discord.Color.gold(), timestamp=now)
            embed.add_field(name="👤 Гравець:", value=interaction.user.display_name, inline=True)
            embed.add_field(name="👨‍💻 Адміністратор:", value=self.admin_name, inline=True)
            embed.add_field(name="⏱ Час обслуговування:", value=time_str, inline=True)
            embed.add_field(name="🌟 Оцінка:", value=stars_str, inline=False)
            embed.add_field(name="💬 Відгук:", value=f"```\n{self.feedback.value}\n```", inline=False)
            embed.set_footer(text="Система автоматичного логування")
            
            await log_channel.send(embed=embed)

        await interaction.response.send_message("✅ Дякуємо за відгук! Канал зараз буде видалено...", ephemeral=True)
        await interaction.channel.delete()

class ConfirmReceiptView(discord.ui.View):
    def __init__(self, admin_name: str, channel_created_at: datetime):
        super().__init__(timeout=None)
        self.admin_name = admin_name
        self.channel_created_at = channel_created_at

    @discord.ui.button(label="Так, отримав", style=discord.ButtonStyle.green, emoji="✅")
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        process_withdrawal(str(interaction.channel.id))
        await interaction.response.send_modal(ReviewModal(self.admin_name, self.channel_created_at))

    @discord.ui.button(label="Ні, не отримав", style=discord.ButtonStyle.red, emoji="❌")
    async def deny_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        for item in self.children:
            item.disabled = True
        await interaction.response.edit_message(view=self)
        
        embed = discord.Embed(
            title="⚠️ Проблема з видачею!", 
            description=f"Гравець **{interaction.user.display_name}** повідомляє, що **НЕ** отримав валюту!\n\nАдміністратор: **{self.admin_name}**, перевірте транзакцію.",
            color=discord.Color.red()
        )
        await interaction.channel.send(embed=embed)

class WithdrawModal(discord.ui.Modal, title='Заявка на видачу валюти'):
    nickname = discord.ui.TextInput(
        label='Ваш ігровий нікнейм та айді', placeholder='Володимир Зеленський | 2', required=True, max_length=100)
    amount = discord.ui.TextInput(
        label='Кількість валюти для зняття', placeholder='123.000.000', required=True, max_length=50)

    async def on_submit(self, interaction: discord.Interaction):
        user_id_str = str(interaction.user.id)
        init_user(user_id_str)
        
        raw_amount_str = ''.join(filter(str.isdigit, self.amount.value))
        requested_amount = int(raw_amount_str) if raw_amount_str else 0

        if requested_amount <= 0:
            await interaction.response.send_message("❌ Введіть коректну суму!", ephemeral=True)
            return

        if requested_amount > users_data[user_id_str]["balance"]:
            await interaction.response.send_message("❌ У вас недостатньо коштів на балансі!", ephemeral=True)
            return

        users_data["server_config"]["ticket_count"] += 1
        ticket_id = users_data["server_config"]["ticket_count"]
        
        balance_str = f'{users_data[user_id_str]["balance"]:,}'.replace(',', '.')
        save_data(users_data)

        guild = interaction.guild
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(read_messages=False),
            interaction.user: discord.PermissionOverwrite(read_messages=True, send_messages=True, attach_files=True)
        }
        
        channel_name = f"видача-{ticket_id:02d}"
        ticket_channel = await guild.create_text_channel(name=channel_name, overwrites=overwrites, position=0)
        
        users_data["server_config"]["tickets"][str(ticket_channel.id)] = {
            "user_id": user_id_str,
            "amount": requested_amount,
            "processed": False
        }
        save_data(users_data)

        embed = discord.Embed(
            title="🎰 Заявка на видачу грошей | Казино", 
            description="Очікуйте, поки адміністратор візьме вашу заявку.",
            color=discord.Color.brand_green()
        )
        embed.add_field(name="👤 Нікнейм гравця та айді:", value=f"`{self.nickname.value}`", inline=False)
        embed.add_field(name="💰 Поточний баланс грошей:", value=f"`{balance_str}`", inline=False)
        embed.add_field(name="💸 Бажана кількість для зняття:", value=f"`{requested_amount:,}`".replace(',', '.'), inline=False)
        embed.set_thumbnail(url=interaction.user.display_avatar.url)
        
        await ticket_channel.send(f"{interaction.user.mention}", embed=embed)
        await interaction.response.send_message(f"✅ Вашу заявку успішно створено: {ticket_channel.mention}", ephemeral=True)

class WithdrawView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=120)

    @discord.ui.button(label="Так", style=discord.ButtonStyle.green, emoji="✅")
    async def confirm_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(WithdrawModal())
        await interaction.delete_original_response()

    @discord.ui.button(label="Ні", style=discord.ButtonStyle.red, emoji="❌")
    async def cancel_btn(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.defer()
        await interaction.delete_original_response()

@client.event
async def on_ready():
    print(f"✅ Бот {client.user} успішно запущений!")

@client.tree.command(name="деп", description="Зробити депозит та отримати випадкову суму")
async def dep(interaction: discord.Interaction):
    if interaction.guild_id != GUILD_ID or interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message("❌ Ця команда недоступна в цьому каналі.", ephemeral=True)
        return

    user_id = str(interaction.user.id)
    init_user(user_id)

    current_time = time.time()
    last_dep = users_data[user_id].get("last_dep", 0)

    if current_time - last_dep < 3600:
        remaining = 3600 - (current_time - last_dep)
        minutes, seconds = divmod(int(remaining), 60)
        
        embed = discord.Embed(
            title="⏳ Зачекайте",
            description=f"До наступної спроби залишилось: **{minutes} хв. | {seconds} сек.**",
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    if random.randint(1, 100) <= 15:
        users_data[user_id]["dep_count"] += 1
        users_data[user_id]["last_dep"] = current_time
        save_data(users_data)
        await interaction.response.send_message("🎰 Ти депнув і нічого не отримав 😢")
        return

    amount = get_random_deposit()
    users_data[user_id]["balance"] += amount
    users_data[user_id]["dep_count"] += 1
    users_data[user_id]["last_dep"] = current_time
    save_data(users_data)

    await interaction.response.send_message(f"🎰 Ти успішно депнув і отримав **{amount:,}** валюти!".replace(',', '.'))

@client.tree.command(name="профіль", description="Переглянути свій профіль та баланс")
async def profile(interaction: discord.Interaction):
    if interaction.guild_id != GUILD_ID or interaction.channel_id != CHANNEL_ID:
        await interaction.response.send_message("❌ Ця команда недоступна в цьому каналі.", ephemeral=True)
        return

    user_id = str(interaction.user.id)
    init_user(user_id)

    bal = f'{users_data[user_id]["balance"]:,}'.replace(',', '.')
    deps = users_data[user_id]["dep_count"]
    withdrawn = f'{users_data[user_id]["withdrawn_amount"]:,}'.replace(',', '.')

    embed = discord.Embed(title="👤 Профіль Гравця", color=discord.Color.purple())
    
    if interaction.user.avatar:
        embed.set_thumbnail(url=interaction.user.avatar.url)
        
    embed.add_field(name="🔹 Ваш nickname:", value=f"`{interaction.user.display_name}`", inline=False)
    embed.add_field(name="💰 Ваш баланс:", value=f"`{bal}`", inline=False)
    embed.add_field(name="🎰 Ви депнули вже:", value=f"`{deps} раз(ів)`", inline=False)
    embed.add_field(name="💸 Ви вже отримали:", value=f"`{withdrawn}`", inline=False)

    await interaction.response.send_message(embed=embed)

@client.tree.command(name="вивід", description="Подати заявку на вивід валюти")
async def withdraw(interaction: discord.Interaction):
    user_id = str(interaction.user.id)
    init_user(user_id)
    
    bal = f'{users_data[user_id]["balance"]:,}'.replace(',', '.')
    await interaction.response.send_message(
        f"Ваш баланс: **{bal}**\nВи впевнені, що хочете розпочати процес виведення валюти?", 
        view=WithdrawView(), ephemeral=True
    )

@client.tree.command(name="взяти", description="[АДМІН] Взяти заявку на розгляд")
@app_commands.default_permissions(administrator=True)
async def take_ticket(interaction: discord.Interaction):
    if not interaction.channel.name.startswith("видача-"):
        await interaction.response.send_message("❌ Цю команду можна використовувати лише в каналах заявок!", ephemeral=True)
        return

    if interaction.channel.id in active_tickets:
        admin_name = active_tickets[interaction.channel.id]["name"]
        embed = discord.Embed(
            description=f"Цю заявку вже взяв на розгляд адміністратор **{admin_name}** ❌",
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    active_tickets[interaction.channel.id] = {
        "id": interaction.user.id,
        "name": interaction.user.display_name
    }

    await interaction.response.send_message("✅ Ви успішно взяли заявку!", ephemeral=True)

    embed = discord.Embed(
        description=f"👨‍💻 Адміністратор **{interaction.user.display_name}** взяв під розгляд вашу заявку! ⏳\n\nОчікуйте переказу коштів.",
        color=discord.Color.blue()
    )
    await interaction.channel.send(embed=embed)

@client.tree.command(name="перевірка", description="[АДМІН] Запросити підтвердження видачі")
@app_commands.default_permissions(administrator=True)
async def check_ticket(interaction: discord.Interaction):
    if not interaction.channel.name.startswith("видача-"):
        await interaction.response.send_message("❌ Цю команду можна використовувати лише в каналах заявок!", ephemeral=True)
        return

    if not is_ticket_owner(interaction.channel.id, interaction.user.id):
        embed = discord.Embed(
            description="❌ Ви не можете використовувати цю команду! Спочатку візьміть заявку командою `/взяти`, або її вже обробляє інший адміністратор.",
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    admin_name = active_tickets[interaction.channel.id]["name"]
    created_at = interaction.channel.created_at

    await interaction.response.send_message("✅ Запит підтвердження надіслано.", ephemeral=True)

    embed = discord.Embed(
        title="💸 Переказ виконано",
        description=f"Адміністратор **{admin_name}** видав вам ігрову валюту.\n\nБудь ласка, перевірте свій баланс у грі та підтвердіть, що ви отримали валюту, натиснувши кнопку нижче.",
        color=discord.Color.orange()
    )
    
    view = ConfirmReceiptView(admin_name, created_at)
    await interaction.channel.send(embed=embed, view=view)

@client.tree.command(name="закрити", description="[АДМІН] Закрити заявку та запустити таймер видалення")
@app_commands.default_permissions(administrator=True)
async def close_ticket(interaction: discord.Interaction):
    if not interaction.channel.name.startswith("видача-"):
        await interaction.response.send_message("❌ Цю команду можна використовувати лише в каналах заявок!", ephemeral=True)
        return

    if not is_ticket_owner(interaction.channel.id, interaction.user.id):
        embed = discord.Embed(
            description="❌ Ви не можете використовувати цю команду! Спочатку візьміть заявку командою `/взяти`, або її вже обробляє інший адміністратор.",
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    admin_name = active_tickets[interaction.channel.id]["name"]
    await interaction.response.send_message("✅ Запит на закриття надіслано гравцю.", ephemeral=True)

    embed = discord.Embed(
        title="❔ Підтвердження",
        description="Ви вже отримали валюту у грі?",
        color=discord.Color.blue()
    )
    
    view = DidYouReceiveView(admin_name)
    await interaction.channel.send(embed=embed, view=view)

@client.tree.command(name="текст", description="[АДМІН] Надіслати Embed повідомлення гравцю")
@app_commands.describe(повідомлення="Текст повідомлення, який побачить гравець")
@app_commands.default_permissions(administrator=True)
async def send_text(interaction: discord.Interaction, повідомлення: str):
    if not interaction.channel.name.startswith("видача-"):
        await interaction.response.send_message("❌ Цю команду можна використовувати лише в каналах заявок!", ephemeral=True)
        return

    if not is_ticket_owner(interaction.channel.id, interaction.user.id):
        embed = discord.Embed(
            description="❌ Ви не можете відправляти повідомлення! Спочатку візьміть заявку командою `/взяти`, або її вже обробляє інший адміністратор.",
            color=discord.Color.red()
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)
        return

    await interaction.response.send_message("✅ Повідомлення надіслано.", ephemeral=True)

    embed = discord.Embed(
        title="✉️ Повідомлення від Адміністрації",
        description=повідомлення,
        color=discord.Color.blue()
    )
    await interaction.channel.send(embed=embed)

@client.tree.command(name="admin", description="[АДМІН] Інструкція по роботі з ботом")
@app_commands.default_permissions(administrator=True)
async def admin_help(interaction: discord.Interaction):
    embed = discord.Embed(
        title="🛠️ Інструкція для Адміністрації",
        description="Привіт! Ось коротка та зрозуміла інструкція про те, як правильно працювати з заявками гравців у нашому боті.",
        color=discord.Color.blurple()
    )
    
    embed.add_field(
        name="1️⃣ `/взяти`", 
        value="**Перше, що треба зробити!** Коли гравець створює заявку (канал `видача-01`), зайдіть туди і напишіть `/взяти`. Це закріпить заявку за вами. Більше ніхто з адмінів не зможе випадково влізти у вашу заявку. Також гравець побачить, що ви почали працювати.", 
        inline=False
    )
    
    embed.add_field(
        name="2️⃣ `/перевірка`", 
        value="Коли ви успішно перекинули валюту гравцеві у грі, напишіть `/перевірка`. Бот запитає у гравця підтвердження і попросить залишити відгук про вашу роботу. (Гроші автоматично спишуться з балансу гравця).", 
        inline=False
    )
    
    embed.add_field(
        name="3️⃣ `/закрити`", 
        value="Використовуйте цю команду, якщо заявку потрібно закрити примусово або виникла спірна ситуація. Бот все одно спише гроші для безпеки, але запропонує гравцю написати скаргу (апеляцію), якщо він так і не отримав гроші.", 
        inline=False
    )
    
    embed.add_field(
        name="4️⃣ `/текст [повідомлення]`", 
        value="Дозволяє красиво спілкуватися з гравцем через Embed повідомлення (в рамочці). Просто напишіть команду і ваш текст, бот перешле це гравцю. Ідеально для попереджень або відповідей.", 
        inline=False
    )
    
    embed.set_footer(text="💡 Важливо: поки ви не напишете /взяти, інші команди працювати не будуть!")
    
    await interaction.response.send_message(embed=embed, ephemeral=True)

client.run(TOKEN)
