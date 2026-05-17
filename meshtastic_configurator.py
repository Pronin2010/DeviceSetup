#!/usr/bin/env python3
"""
Meshtastic Configurator v2.7.15
Массовая настройка и прошивка узлов Meshtastic по USB (Serial)
Поддержка: T-Beam, T-Echo, T-LoRa, RAK WisBlock, Heltec v2/v3

Архитектурные правила:
1. time.sleep(1.5) после КАЖДОГО sendConfig/sendChannel (Flash nRF52840)
2. Все Serial-операции в threading.Thread, GUI через app.after()
3. T-Echo блокирует вкладку WiFi
4. Каналы через sendChannel(0, config_dict), psk как строка
5. Пресеты в channel_presets.json
"""

import customtkinter as ctk
import tkinter as tk
from tkinter import simpledialog, messagebox
import threading
import time
import json
import os
import sys
import base64
import secrets
import serial.tools.list_ports

# ─── Глобальные константы ────────────────────────────────────────────────────
APP_TITLE = "Meshtastic Configurator v2.7.15"
APP_SIZE = "1100x750"
PRESETS_FILE = os.path.join(os.path.dirname(os.path.abspath(sys.argv[0])), "channel_presets.json")
CONFIG_SLEEP = 1.5  # Критически важно для nRF52840 Flash-write

DEVICE_TYPES = [
    "T-Beam",
    "T-Echo",
    "T-LoRa V2.1",
    "RAK WisBlock",
    "Heltec V2",
    "Heltec V3",
    "Generic nRF52",
    "Generic ESP32",
]

REGION_OPTIONS = [
    "UNSET", "US", "EU_433", "EU_868", "CN",
    "JP", "ANZ", "KR", "TW", "RU", "IN",
    "NZ_865", "TH", "LORA_24", "UA_433", "UA_868",
]

PSK_TYPES = [
    "По умолчанию (AQ==)",
    "Без шифрования (пустой)",
    "Пользовательский",
]

PSK_LENGTH_OPTIONS = [
    "128 бит (16 байт)",
    "256 бит (32 байта)",
]

ROLE_OPTIONS = [
    "CLIENT", "CLIENT_MUTE", "ROUTER", "REPEATER",
    "TRACKER", "SENSOR", "TAK", "CLIENT_HIDDEN",
]

MODEM_PRESETS = [
    "LONG_FAST", "LONG_MODERATE", "LONG_SLOW",
    "MEDIUM_FAST", "MEDIUM_SLOW",
    "SHORT_FAST", "SHORT_SLOW",
    "VERY_LONG_SLOW",
]

# Цветовая палитра Windows 11 (тёмная тема)
C_BG = "#1e1e1e"
C_FG = "#e0e0e0"
C_ACCENT = "#60cdff"
C_ACCENT_HOVER = "#4db8e8"
C_DANGER = "#ff6b6b"
C_SUCCESS = "#51cf66"
C_WARN = "#ffd43b"
C_INPUT_BG = "#2d2d2d"
C_INPUT_FG = "#e0e0e0"
C_TAB_BG = "#252526"
C_LOG_BG = "#1a1a1a"
C_LOG_FG = "#cccccc"
C_BORDER = "#3e3e3e"
C_DISABLED = "#555555"


class MeshtasticConfigurator(ctk.CTk):
    """Главный класс приложения Meshtastic Configurator."""

    def __init__(self):
        super().__init__()

        # ─── Настройка окна ──────────────────────────────────────────────
        self.title(APP_TITLE)
        self.geometry(APP_SIZE)
        self.minsize(900, 600)
        self.configure(fg_color=C_BG)

        # Настройка CustomTkinter
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        # ─── Состояние приложения ─────────────────────────────────────────
        self.interface = None
        self.connected = False
        self.device_type = tk.StringVar(value=DEVICE_TYPES[0])
        self.com_port = tk.StringVar(value="")
        self.is_applying = False

        # Переменные вкладки LoRa/ID
        self.lora_region = tk.StringVar(value="UNSET")
        self.lora_modem_preset = tk.StringVar(value="LONG_FAST")
        self.lora_hop_limit = tk.StringVar(value="3")
        self.node_num = tk.StringVar(value="")
        self.node_name = tk.StringVar(value="")
        self.lora_tx_power = tk.StringVar(value="")

        # Переменные вкладки Устройство
        self.device_role = tk.StringVar(value="CLIENT")
        self.device_reboot = tk.BooleanVar(value=False)

        # Переменные вкладки Питание/Экран
        self.power_on_delay = tk.StringVar(value="0")
        self.power_sds = tk.StringVar(value="0")
        self.power_ls_secs = tk.StringVar(value="0")
        self.power_min_wake_secs = tk.StringVar(value="0")
        self.screen_on_secs = tk.StringVar(value="0")
        self.screen_auto_off = tk.BooleanVar(value=True)

        # Переменные вкладки Позиция/GPS
        self.gps_enabled = tk.BooleanVar(value=True)
        self.gps_fixed_position = tk.BooleanVar(value=False)
        self.gps_update_interval = tk.StringVar(value="60")
        self.gps_rx_pin = tk.StringVar(value="")
        self.gps_tx_pin = tk.StringVar(value="")

        # Переменные вкладки Сеть (WiFi)
        self.wifi_ssid = tk.StringVar(value="")
        self.wifi_psk = tk.StringVar(value="")
        self.wifi_enabled = tk.BooleanVar(value=False)

        # Переменные вкладки Каналы
        self.ch_name = tk.StringVar(value="")
        self.ch_psk_type = tk.StringVar(value=PSK_TYPES[0])
        self.ch_psk_custom = tk.StringVar(value="")
        self.ch_uplink = tk.BooleanVar(value=True)
        self.ch_downlink = tk.BooleanVar(value=True)

        # Переменные вкладки Модули
        self.module_telemetry = tk.BooleanVar(value=True)
        self.module_telemetry_interval = tk.StringVar(value="900")
        self.module_environment = tk.BooleanVar(value=False)
        self.module_environment_interval = tk.StringVar(value="300")
        self.module_range_test = tk.BooleanVar(value=False)
        self.module_store_forward = tk.BooleanVar(value=False)
        self.module_neighbor_info = tk.BooleanVar(value=False)
        self.module_neighbor_interval = tk.StringVar(value="900")
        self.module_detection = tk.BooleanVar(value=False)
        self.module_ambient_lighting = tk.BooleanVar(value=False)
        self.module_canned_message = tk.BooleanVar(value=False)
        self.module_remote_hardware = tk.BooleanVar(value=False)
        self.module_paxcounter = tk.BooleanVar(value=False)

        # ─── Построение GUI ───────────────────────────────────────────────
        self._build_gui()

        # ─── Первичное обнаружение портов ─────────────────────────────────
        self._refresh_ports()

        # Обработка закрытия окна
        self.protocol("WM_DELETE_WINDOW", self._on_closing)

    # ══════════════════════════════════════════════════════════════════════
    #  ПОСТРОЕНИЕ GUI
    # ══════════════════════════════════════════════════════════════════════

    def _build_gui(self):
        """Создаёт все элементы интерфейса."""

        # ─── Верхняя панель ───────────────────────────────────────────────
        self._build_top_panel()

        # ─── Основная область с вкладками ─────────────────────────────────
        self.tabview = ctk.CTkTabview(
            self,
            fg_color=C_TAB_BG,
            segmented_button_fg_color=C_BG,
            segmented_button_selected_color=C_ACCENT,
            segmented_button_unselected_color=C_INPUT_BG,
            segmented_button_selected_hover_color=C_ACCENT_HOVER,
            segmented_button_unselected_hover_color=C_DISABLED,
            text_color=C_FG,
            corner_radius=8,
        )
        self.tabview.pack(fill="both", expand=True, padx=12, pady=(4, 0))

        # Создание вкладок
        self.tab_lora = self.tabview.add("📡 LoRa / ID")
        self.tab_device = self.tabview.add("⚙️ Устройство")
        self.tab_power = self.tabview.add("🔋 Питание / Экран")
        self.tab_gps = self.tabview.add("📍 Позиция / GPS")
        self.tab_wifi = self.tabview.add("🌐 Сеть (WiFi)")
        self.tab_channels = self.tabview.add("🔀 Каналы")
        self.tab_modules = self.tabview.add("🧩 Модули")

        # Заполнение вкладок
        self._build_tab_lora()
        self._build_tab_device()
        self._build_tab_power()
        self._build_tab_gps()
        self._build_tab_wifi()
        self._build_tab_channels()
        self._build_tab_modules()

        # ─── Нижняя панель ────────────────────────────────────────────────
        self._build_bottom_panel()

    # ─── Верхняя панель ───────────────────────────────────────────────────

    def _build_top_panel(self):
        """Верхняя панель: COM-порт, Обновить, Подключить, Тип устройства."""
        frame = ctk.CTkFrame(self, fg_color=C_BG, height=60)
        frame.pack(fill="x", padx=12, pady=(12, 4))
        frame.pack_propagate(False)

        # COM-порт
        lbl_port = ctk.CTkLabel(frame, text="COM-порт:", text_color=C_FG,
                                font=ctk.CTkFont(size=13, weight="bold"))
        lbl_port.pack(side="left", padx=(8, 4))

        self.combo_port = ctk.CTkComboBox(
            frame, variable=self.com_port, values=[""],
            width=160, height=34,
            fg_color=C_INPUT_BG, text_color=C_INPUT_FG,
            border_color=C_BORDER, button_color=C_ACCENT,
            button_hover_color=C_ACCENT_HOVER,
        )
        self.combo_port.pack(side="left", padx=4)

        # Кнопка обновления портов
        btn_refresh = ctk.CTkButton(
            frame, text="🔄 Обновить", width=110, height=34,
            fg_color=C_INPUT_BG, text_color=C_FG,
            hover_color=C_DISABLED,
            border_color=C_BORDER, border_width=1,
            command=self._refresh_ports,
        )
        btn_refresh.pack(side="left", padx=4)

        # Кнопка подключения
        self.btn_connect = ctk.CTkButton(
            frame, text="🔌 Подключить", width=130, height=34,
            fg_color=C_ACCENT, text_color="#000000",
            hover_color=C_ACCENT_HOVER,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._toggle_connection,
        )
        self.btn_connect.pack(side="left", padx=4)

        # Разделитель
        sep = ctk.CTkFrame(frame, width=2, height=30, fg_color=C_BORDER)
        sep.pack(side="left", padx=16)

        # Тип устройства
        lbl_dev = ctk.CTkLabel(frame, text="Устройство:", text_color=C_FG,
                               font=ctk.CTkFont(size=13, weight="bold"))
        lbl_dev.pack(side="left", padx=(4, 4))

        self.combo_device = ctk.CTkComboBox(
            frame, variable=self.device_type, values=DEVICE_TYPES,
            width=180, height=34,
            fg_color=C_INPUT_BG, text_color=C_INPUT_FG,
            border_color=C_BORDER, button_color=C_ACCENT,
            button_hover_color=C_ACCENT_HOVER,
            command=self._on_device_type_change,
        )
        self.combo_device.pack(side="left", padx=4)

        # Индикатор статуса
        self.lbl_status = ctk.CTkLabel(
            frame, text="⬤ Отключено", text_color=C_DANGER,
            font=ctk.CTkFont(size=12, weight="bold"),
        )
        self.lbl_status.pack(side="right", padx=12)

    # ─── Вкладка: LoRa / ID ───────────────────────────────────────────────

    def _build_tab_lora(self):
        tab = self.tab_lora

        # --- Секция: Идентификация узла ---
        sec_id = self._create_section(tab, "Идентификация узла")
        sec_id.pack(fill="x", padx=12, pady=(12, 6))

        row = ctk.CTkFrame(sec_id, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(row, "Имя узла:", self.node_name, width=260)
        self._labelled_entry(row, "Номер узла:", self.node_num, width=200, readonly=True)

        # --- Секция: Настройки LoRa ---
        sec_lora = self._create_section(tab, "Настройки LoRa")
        sec_lora.pack(fill="x", padx=12, pady=6)

        row1 = ctk.CTkFrame(sec_lora, fg_color="transparent")
        row1.pack(fill="x", padx=8, pady=4)
        self._labelled_combo(row1, "Регион:", self.lora_region, REGION_OPTIONS, width=180)
        self._labelled_combo(row1, "Модем:", self.lora_modem_preset, MODEM_PRESETS, width=200)

        row2 = ctk.CTkFrame(sec_lora, fg_color="transparent")
        row2.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(row2, "Hop Limit:", self.lora_hop_limit, width=80)
        self._labelled_entry(row2, "TX Power (дБм):", self.lora_tx_power, width=100,
                             placeholder="Авто")

    # ─── Вкладка: Устройство ──────────────────────────────────────────────

    def _build_tab_device(self):
        tab = self.tab_device

        sec = self._create_section(tab, "Роль устройства")
        sec.pack(fill="x", padx=12, pady=(12, 6))

        row = ctk.CTkFrame(sec, fg_color="transparent")
        row.pack(fill="x", padx=8, pady=8)
        self._labelled_combo(row, "Роль:", self.device_role, ROLE_OPTIONS, width=220)

        sec2 = self._create_section(tab, "Управление")
        sec2.pack(fill="x", padx=12, pady=6)

        row2 = ctk.CTkFrame(sec2, fg_color="transparent")
        row2.pack(fill="x", padx=8, pady=8)

        self.chk_reboot = ctk.CTkCheckBox(
            row2, text="Перезагрузить после применения настроек",
            variable=self.device_reboot,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_reboot.pack(side="left", padx=8)

    # ─── Вкладка: Питание / Экран ─────────────────────────────────────────

    def _build_tab_power(self):
        tab = self.tab_power

        sec = self._create_section(tab, "Настройки питания")
        sec.pack(fill="x", padx=12, pady=(12, 6))

        r1 = ctk.CTkFrame(sec, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r1, "Задержка включения (с):", self.power_on_delay, width=100)
        self._labelled_entry(r1, "Глубокий сон (с):", self.power_sds, width=100)

        r2 = ctk.CTkFrame(sec, fg_color="transparent")
        r2.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r2, "Light Sleep (с):", self.power_ls_secs, width=100)
        self._labelled_entry(r2, "Мин. пробуждение (с):", self.power_min_wake_secs, width=100)

        sec2 = self._create_section(tab, "Настройки экрана")
        sec2.pack(fill="x", padx=12, pady=6)

        r3 = ctk.CTkFrame(sec2, fg_color="transparent")
        r3.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r3, "Время активности экрана (с):", self.screen_on_secs, width=100)

        self.chk_screen_auto = ctk.CTkCheckBox(
            sec2, text="Автовыключение экрана",
            variable=self.screen_auto_off,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_screen_auto.pack(padx=16, pady=4, anchor="w")

    # ─── Вкладка: Позиция / GPS ───────────────────────────────────────────

    def _build_tab_gps(self):
        tab = self.tab_gps

        sec = self._create_section(tab, "Настройки GPS / Позиции")
        sec.pack(fill="x", padx=12, pady=(12, 6))

        r1 = ctk.CTkFrame(sec, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=4)
        self.chk_gps = ctk.CTkCheckBox(
            r1, text="GPS включён", variable=self.gps_enabled,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_gps.pack(side="left", padx=8)

        self.chk_fixed_pos = ctk.CTkCheckBox(
            r1, text="Фиксированная позиция", variable=self.gps_fixed_position,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_fixed_pos.pack(side="left", padx=16)

        r2 = ctk.CTkFrame(sec, fg_color="transparent")
        r2.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r2, "Интервал обновления (с):", self.gps_update_interval, width=100)

        r3 = ctk.CTkFrame(sec, fg_color="transparent")
        r3.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r3, "GPS RX Pin:", self.gps_rx_pin, width=100, placeholder="—")
        self._labelled_entry(r3, "GPS TX Pin:", self.gps_tx_pin, width=100, placeholder="—")

    # ─── Вкладка: Сеть (WiFi) ─────────────────────────────────────────────

    def _build_tab_wifi(self):
        tab = self.tab_wifi

        # Фрейм-обёртка для отключения всей вкладки
        self.wifi_inner = ctk.CTkFrame(tab, fg_color="transparent")
        self.wifi_inner.pack(fill="both", expand=True, padx=12, pady=12)

        self.lbl_wifi_warning = ctk.CTkLabel(
            self.wifi_inner,
            text="⚠️ T-Echo не поддерживает WiFi. Вкладка заблокирована.",
            text_color=C_WARN,
            font=ctk.CTkFont(size=14, weight="bold"),
        )

        sec = self._create_section(self.wifi_inner, "Настройки WiFi")
        sec.pack(fill="x", pady=(0, 8))

        self.chk_wifi = ctk.CTkCheckBox(
            sec, text="WiFi включён", variable=self.wifi_enabled,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_wifi.pack(padx=16, pady=8, anchor="w")

        r1 = ctk.CTkFrame(sec, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r1, "SSID:", self.wifi_ssid, width=280)
        self._labelled_entry(r1, "Пароль:", self.wifi_psk, width=280, show="●")

    # ─── Вкладка: Каналы ──────────────────────────────────────────────────

    def _build_tab_channels(self):
        tab = self.tab_channels

        # --- Primary Channel ---
        sec_ch = self._create_section(tab, "Primary Channel (Индекс 0)")
        sec_ch.pack(fill="x", padx=12, pady=(12, 6))

        r1 = ctk.CTkFrame(sec_ch, fg_color="transparent")
        r1.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r1, "Имя канала:", self.ch_name, width=220)

        r2 = ctk.CTkFrame(sec_ch, fg_color="transparent")
        r2.pack(fill="x", padx=8, pady=4)
        self._labelled_combo(r2, "Тип PSK:", self.ch_psk_type, PSK_TYPES, width=280)

        r3 = ctk.CTkFrame(sec_ch, fg_color="transparent")
        r3.pack(fill="x", padx=8, pady=4)
        self._labelled_entry(r3, "Пользовательский PSK:", self.ch_psk_custom, width=340,
                             placeholder="Base64 или Hex ключ")

        # Строка генерации ключа
        r_gen = ctk.CTkFrame(sec_ch, fg_color="transparent")
        r_gen.pack(fill="x", padx=8, pady=(0, 4))

        lbl_gen = ctk.CTkLabel(r_gen, text="Длина ключа:", text_color=C_FG,
                               font=ctk.CTkFont(size=12))
        lbl_gen.pack(side="left", padx=(8, 4))

        self.psk_length_var = tk.StringVar(value=PSK_LENGTH_OPTIONS[0])
        self.combo_psk_length = ctk.CTkComboBox(
            r_gen, variable=self.psk_length_var, values=PSK_LENGTH_OPTIONS,
            width=200, height=30,
            fg_color=C_INPUT_BG, text_color=C_INPUT_FG,
            border_color=C_BORDER, button_color=C_ACCENT,
            button_hover_color=C_ACCENT_HOVER,
        )
        self.combo_psk_length.pack(side="left", padx=4)

        btn_generate = ctk.CTkButton(
            r_gen, text="🔑 Сгенерировать", width=160, height=30,
            fg_color=C_ACCENT, text_color="#000000",
            hover_color=C_ACCENT_HOVER,
            font=ctk.CTkFont(size=12, weight="bold"),
            command=self._generate_psk,
        )
        btn_generate.pack(side="left", padx=8)

        btn_copy = ctk.CTkButton(
            r_gen, text="📋 Копировать", width=120, height=30,
            fg_color=C_INPUT_BG, text_color=C_FG,
            hover_color=C_DISABLED,
            border_color=C_BORDER, border_width=1,
            command=self._copy_psk,
        )
        btn_copy.pack(side="left", padx=4)

        r4 = ctk.CTkFrame(sec_ch, fg_color="transparent")
        r4.pack(fill="x", padx=8, pady=4)
        self.chk_uplink = ctk.CTkCheckBox(
            r4, text="Uplink", variable=self.ch_uplink,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_uplink.pack(side="left", padx=8)

        self.chk_downlink = ctk.CTkCheckBox(
            r4, text="Downlink", variable=self.ch_downlink,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_downlink.pack(side="left", padx=8)

        # --- Пресеты ---
        sec_preset = self._create_section(tab, "Пресеты каналов")
        sec_preset.pack(fill="x", padx=12, pady=6)

        r_p1 = ctk.CTkFrame(sec_preset, fg_color="transparent")
        r_p1.pack(fill="x", padx=8, pady=4)

        self.lbl_preset = ctk.CTkLabel(r_p1, text="Текущий пресет:", text_color=C_FG,
                                       font=ctk.CTkFont(size=13))
        self.lbl_preset.pack(side="left", padx=8)

        self.combo_preset = ctk.CTkComboBox(
            r_p1, values=["— Нет —"], width=220, height=34,
            fg_color=C_INPUT_BG, text_color=C_INPUT_FG,
            border_color=C_BORDER, button_color=C_ACCENT,
            button_hover_color=C_ACCENT_HOVER,
        )
        self.combo_preset.pack(side="left", padx=4)

        btn_load = ctk.CTkButton(
            r_p1, text="📂 Загрузить", width=110, height=34,
            fg_color=C_ACCENT, text_color="#000000",
            hover_color=C_ACCENT_HOVER,
            command=self._load_preset,
        )
        btn_load.pack(side="left", padx=4)

        r_p2 = ctk.CTkFrame(sec_preset, fg_color="transparent")
        r_p2.pack(fill="x", padx=8, pady=4)

        btn_save = ctk.CTkButton(
            r_p2, text="💾 Сохранить пресет", width=160, height=34,
            fg_color=C_SUCCESS, text_color="#000000",
            hover_color="#46b85c",
            command=self._save_preset,
        )
        btn_save.pack(side="left", padx=8)

        btn_delete = ctk.CTkButton(
            r_p2, text="🗑️ Удалить", width=110, height=34,
            fg_color=C_DANGER, text_color="#ffffff",
            hover_color="#e55a5a",
            command=self._delete_preset,
        )
        btn_delete.pack(side="left", padx=4)

        self._refresh_presets()

    # ─── Вкладка: Модули ──────────────────────────────────────────────────

    def _build_tab_modules(self):
        tab = self.tab_modules

        # --- Telemetry ---
        sec_t = self._create_section(tab, "Telemetry")
        sec_t.pack(fill="x", padx=12, pady=(12, 6))

        r = ctk.CTkFrame(sec_t, fg_color="transparent")
        r.pack(fill="x", padx=8, pady=4)
        self.chk_telemetry = ctk.CTkCheckBox(
            r, text="Telemetry включён", variable=self.module_telemetry,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_telemetry.pack(side="left", padx=8)
        self._labelled_entry(r, "Интервал (с):", self.module_telemetry_interval, width=100)

        # --- Environment ---
        sec_e = self._create_section(tab, "Environment (BME280/BME680)")
        sec_e.pack(fill="x", padx=12, pady=6)

        r2 = ctk.CTkFrame(sec_e, fg_color="transparent")
        r2.pack(fill="x", padx=8, pady=4)
        self.chk_env = ctk.CTkCheckBox(
            r2, text="Environment включён", variable=self.module_environment,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_env.pack(side="left", padx=8)
        self._labelled_entry(r2, "Интервал (с):", self.module_environment_interval, width=100)

        # --- Neighbor Info ---
        sec_n = self._create_section(tab, "Neighbor Info")
        sec_n.pack(fill="x", padx=12, pady=6)

        r3 = ctk.CTkFrame(sec_n, fg_color="transparent")
        r3.pack(fill="x", padx=8, pady=4)
        self.chk_neighbor = ctk.CTkCheckBox(
            r3, text="Neighbor Info включён", variable=self.module_neighbor_info,
            text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
            border_color=C_BORDER,
        )
        self.chk_neighbor.pack(side="left", padx=8)
        self._labelled_entry(r3, "Интервал (с):", self.module_neighbor_interval, width=100)

        # --- Прочие модули ---
        sec_o = self._create_section(tab, "Прочие модули")
        sec_o.pack(fill="x", padx=12, pady=6)

        others = [
            ("Range Test", self.module_range_test, self.chk_range_test_var := tk.BooleanVar(value=False)),
            ("Store & Forward", self.module_store_forward, self.chk_store_fwd_var := tk.BooleanVar(value=False)),
            ("Detection Sensor", self.module_detection, self.chk_detection_var := tk.BooleanVar(value=False)),
            ("Ambient Lighting", self.module_ambient_lighting, self.chk_ambient_var := tk.BooleanVar(value=False)),
            ("Canned Message", self.module_canned_message, self.chk_canned_var := tk.BooleanVar(value=False)),
            ("Remote Hardware", self.module_remote_hardware, self.chk_remote_hw_var := tk.BooleanVar(value=False)),
            ("PAX Counter", self.module_paxcounter, self.chk_pax_var := tk.BooleanVar(value=False)),
        ]

        for i, (name, var, _) in enumerate(others):
            row = ctk.CTkFrame(sec_o, fg_color="transparent")
            row.pack(fill="x", padx=8, pady=2)
            chk = ctk.CTkCheckBox(
                row, text=name, variable=var,
                text_color=C_FG, fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER,
                border_color=C_BORDER,
            )
            chk.pack(side="left", padx=8)

    # ─── Нижняя панель ────────────────────────────────────────────────────

    def _build_bottom_panel(self):
        """Кнопка 'Применить' и лог."""
        frame = ctk.CTkFrame(self, fg_color=C_BG, height=180)
        frame.pack(fill="x", padx=12, pady=(4, 12))
        frame.pack_propagate(False)

        # Кнопка Применить
        self.btn_apply = ctk.CTkButton(
            frame, text="✅ Применить все настройки", width=250, height=40,
            fg_color=C_SUCCESS, text_color="#000000",
            hover_color="#46b85c",
            font=ctk.CTkFont(size=14, weight="bold"),
            command=self._apply_all,
        )
        self.btn_apply.pack(pady=(8, 4))

        # Лог
        log_label = ctk.CTkLabel(frame, text="📋 Лог:", text_color=C_FG,
                                 font=ctk.CTkFont(size=12, weight="bold"))
        log_label.pack(anchor="w", padx=8)

        self.txt_log = ctk.CTkTextbox(
            frame, height=100,
            fg_color=C_LOG_BG, text_color=C_LOG_FG,
            font=ctk.CTkFont(family="Consolas", size=11),
            border_color=C_BORDER, border_width=1,
            corner_radius=6,
            state="disabled",
        )
        self.txt_log.pack(fill="both", expand=True, padx=8, pady=(2, 8))

    # ══════════════════════════════════════════════════════════════════════
    #  ВСПОМОГАТЕЛЬНЫЕ МЕТОДЫ GUI
    # ══════════════════════════════════════════════════════════════════════

    def _create_section(self, parent, title):
        """Создаёт рамку секции с заголовком."""
        frame = ctk.CTkFrame(parent, fg_color=C_TAB_BG, border_color=C_BORDER, border_width=1)
        lbl = ctk.CTkLabel(frame, text=title, text_color=C_ACCENT,
                           font=ctk.CTkFont(size=13, weight="bold"))
        lbl.pack(anchor="w", padx=12, pady=(8, 2))
        return frame

    def _labelled_entry(self, parent, label, variable, width=200, readonly=False,
                        placeholder="", show=None):
        """Создаёт пару label + entry в строке."""
        lbl = ctk.CTkLabel(parent, text=label, text_color=C_FG,
                           font=ctk.CTkFont(size=12))
        lbl.pack(side="left", padx=(8, 4))

        entry = ctk.CTkEntry(
            parent, textvariable=variable, width=width, height=30,
            fg_color=C_INPUT_BG, text_color=C_INPUT_FG,
            border_color=C_BORDER, placeholder_text=placeholder,
        )
        if show:
            entry.configure(show=show)
        if readonly:
            entry.configure(state="disabled")
        entry.pack(side="left", padx=4)
        return entry

    def _labelled_combo(self, parent, label, variable, values, width=200):
        """Создаёт пару label + combobox в строке."""
        lbl = ctk.CTkLabel(parent, text=label, text_color=C_FG,
                           font=ctk.CTkFont(size=12))
        lbl.pack(side="left", padx=(8, 4))

        combo = ctk.CTkComboBox(
            parent, variable=variable, values=values, width=width, height=30,
            fg_color=C_INPUT_BG, text_color=C_INPUT_FG,
            border_color=C_BORDER, button_color=C_ACCENT,
            button_hover_color=C_ACCENT_HOVER,
        )
        combo.pack(side="left", padx=4)
        return combo

    # ══════════════════════════════════════════════════════════════════════
    #  ОБРАБОТЧИКИ СОБЫТИЙ
    # ══════════════════════════════════════════════════════════════════════

    def _log(self, message):
        """Потокобезопасное добавление записи в лог."""
        def _append():
            self.txt_log.configure(state="normal")
            timestamp = time.strftime("%H:%M:%S")
            self.txt_log.insert("end", f"[{timestamp}] {message}\n")
            self.txt_log.see("end")
            self.txt_log.configure(state="disabled")
        self.after(0, _append)

    def _set_status(self, text, color):
        """Обновляет индикатор статуса."""
        def _update():
            self.lbl_status.configure(text=text, text_color=color)
        self.after(0, _update)

    def _generate_psk(self):
        """Генерирует случайный PSK-ключ и заполняет поле (ПРАВИЛО 4)."""
        length_str = self.psk_length_var.get()
        if "128" in length_str:
            num_bytes = 16
        else:
            num_bytes = 32

        # Генерация криптографически стойкого случайного ключа
        raw_bytes = secrets.token_bytes(num_bytes)
        b64_key = base64.b64encode(raw_bytes).decode("ascii")

        # Заполняем поле и переключаем тип на "Пользовательский"
        self.ch_psk_custom.set(b64_key)
        self.ch_psk_type.set(PSK_TYPES[2])

        hex_preview = raw_bytes.hex().upper()
        self._log(f"🔑 Сгенерирован PSK: {b64_key}")
        self._log(f"   Длина: {num_bytes * 8} бит ({num_bytes} байт)")
        self._log(f"   Hex: {hex_preview}")

    def _copy_psk(self):
        """Копирует текущий PSK в буфер обмена."""
        psk = self.ch_psk_custom.get().strip()
        if not psk:
            self._log("⚠️ Нет ключа для копирования")
            return
        self.clipboard_clear()
        self.clipboard_append(psk)
        self._log(f"📋 PSK скопирован в буфер обмена: {psk[:20]}...")

    def _refresh_ports(self):
        """Обновляет список доступных COM-портов."""
        ports = [p.device for p in serial.tools.list_ports.comports()]
        if not ports:
            ports = [""]
        self.combo_port.configure(values=ports)
        if ports and ports[0] != "":
            self.com_port.set(ports[0])
        self._log(f"Найдено COM-портов: {len(ports) if ports[0] else 0}")

    def _on_device_type_change(self, choice):
        """Блокирует WiFi-вкладку для T-Echo (ПРАВИЛО 3)."""
        if choice == "T-Echo":
            # Показываем предупреждение, скрываем настройки
            self.lbl_wifi_warning.pack(pady=(12, 4), before=self.wifi_inner.winfo_children()[0])
            # Отключаем все виджеты WiFi
            self._set_wifi_state("disabled")
            self._log("⚠️ T-Echo: WiFi вкладка заблокирована (аппаратное ограничение)")
        else:
            self.lbl_wifi_warning.pack_forget()
            self._set_wifi_state("normal")

    def _set_wifi_state(self, state):
        """Устанавливает состояние всех виджетов на вкладке WiFi."""
        for child in self.wifi_inner.winfo_children():
            try:
                if isinstance(child, (ctk.CTkCheckBox, ctk.CTkEntry, ctk.CTkComboBox)):
                    child.configure(state=state)
                # Рекурсивно обходим вложенные фреймы
                for sub in child.winfo_children():
                    if isinstance(sub, (ctk.CTkCheckBox, ctk.CTkEntry, ctk.CTkComboBox)):
                        sub.configure(state=state)
                    for sub2 in sub.winfo_children():
                        if isinstance(sub2, (ctk.CTkCheckBox, ctk.CTkEntry, ctk.CTkComboBox)):
                            sub2.configure(state=state)
            except (ValueError, AttributeError):
                pass

    def _toggle_connection(self):
        """Подключение / отключение от устройства."""
        if self.connected:
            self._disconnect()
        else:
            self._connect()

    def _connect(self):
        """Подключение к Meshtastic-узлу по Serial (в отдельном потоке)."""
        port = self.com_port.get()
        if not port:
            self._log("❌ Не выбран COM-порт")
            return

        def _do_connect():
            try:
                self.after(0, lambda: self._set_status("⏳ Подключение...", C_WARN))
                self._log(f"🔌 Подключение к {port}...")

                import meshtastic
                import meshtastic.serial_interface

                self.interface = meshtastic.serial_interface.SerialInterface(
                    devPath=port
                )
                # Дать время на установку соединения
                time.sleep(2)

                if self.interface is None:
                    raise ConnectionError("Не удалось создать интерфейс")

                self.connected = True
                self.after(0, lambda: self.btn_connect.configure(
                    text="🔌 Отключить", fg_color=C_DANGER, hover_color="#e55a5a"
                ))
                self.after(0, lambda: self._set_status("⬤ Подключено", C_SUCCESS))
                self._log(f"✅ Успешно подключено к {port}")

                # Чтение текущего конфига
                self._read_current_config()

            except Exception as e:
                self.connected = False
                self.interface = None
                self.after(0, lambda: self._set_status("⬤ Ошибка", C_DANGER))
                self._log(f"❌ Ошибка подключения: {e}")

        threading.Thread(target=_do_connect, daemon=True).start()

    def _disconnect(self):
        """Отключение от устройства."""
        try:
            if self.interface:
                self.interface.close()
        except Exception:
            pass
        self.interface = None
        self.connected = False
        self.btn_connect.configure(
            text="🔌 Подключить", fg_color=C_ACCENT, hover_color=C_ACCENT_HOVER
        )
        self._set_status("⬤ Отключено", C_DANGER)
        self._log("🔌 Отключено от устройства")

    def _read_current_config(self):
        """Читает текущую конфигурацию из устройства и заполняет поля."""
        if not self.interface:
            return

        def _do_read():
            try:
                self._log("📖 Чтение текущей конфигурации...")
                node_info = self.interface.getMyNodeInfo()
                if node_info:
                    num = node_info.get("num", "")
                    user = node_info.get("user", {})
                    name = user.get("longName", "")
                    self.after(0, lambda: self.node_num.set(str(num)))
                    self.after(0, lambda: self.node_name.set(name))

                # Читаем конфигурацию LoRa
                config = self.interface.getNodeConfig()
                if config:
                    lora = getattr(config, "lora", None)
                    if lora:
                        region = lora.region if hasattr(lora, "region") else 0
                        modem = lora.modem_preset if hasattr(lora, "modem_preset") else 0
                        hop = lora.hop_limit if hasattr(lora, "hop_limit") else 3
                        tx = lora.tx_power if hasattr(lora, "tx_power") else 0

                        region_name = REGION_OPTIONS[region] if region < len(REGION_OPTIONS) else "UNSET"
                        modem_name = MODEM_PRESETS[modem] if modem < len(MODEM_PRESETS) else "LONG_FAST"

                        self.after(0, lambda: self.lora_region.set(region_name))
                        self.after(0, lambda: self.lora_modem_preset.set(modem_name))
                        self.after(0, lambda: self.lora_hop_limit.set(str(hop)))
                        if tx > 0:
                            self.after(0, lambda: self.lora_tx_power.set(str(tx)))

                    device = getattr(config, "device", None)
                    if device:
                        role = device.role if hasattr(device, "role") else 0
                        role_name = ROLE_OPTIONS[role] if role < len(ROLE_OPTIONS) else "CLIENT"
                        self.after(0, lambda: self.device_role.set(role_name))

                    position = getattr(config, "position", None)
                    if position:
                        gps_en = position.gps_enabled if hasattr(position, "gps_enabled") else True
                        fixed = position.fixed_position if hasattr(position, "fixed_position") else False
                        interval = position.position_broadcast_secs if hasattr(position, "position_broadcast_secs") else 60
                        self.after(0, lambda: self.gps_enabled.set(gps_en))
                        self.after(0, lambda: self.gps_fixed_position.set(fixed))
                        self.after(0, lambda: self.gps_update_interval.set(str(interval)))

                    power = getattr(config, "power", None)
                    if power:
                        on_delay = power.on_battery_shutdown_after_secs if hasattr(power, "on_battery_shutdown_after_secs") else 0
                        sds = power.sds_secs if hasattr(power, "sds_secs") else 0
                        ls = power.ls_secs if hasattr(power, "ls_secs") else 0
                        min_wake = power.min_wake_secs if hasattr(power, "min_wake_secs") else 0
                        self.after(0, lambda: self.power_on_delay.set(str(on_delay)))
                        self.after(0, lambda: self.power_sds.set(str(sds)))
                        self.after(0, lambda: self.power_ls_secs.set(str(ls)))
                        self.after(0, lambda: self.power_min_wake_secs.set(str(min_wake)))

                    network = getattr(config, "network", None)
                    if network:
                        wifi_ssid_val = network.wifi_ssid if hasattr(network, "wifi_ssid") else ""
                        wifi_psk_val = network.wifi_psk if hasattr(network, "wifi_psk") else ""
                        self.after(0, lambda: self.wifi_ssid.set(wifi_ssid_val))
                        self.after(0, lambda: self.wifi_psk.set(wifi_psk_val))

                # Читаем каналы
                channels = self.interface.getChannelInfo()
                if channels:
                    for ch_info in channels:
                        idx = ch_info.index if hasattr(ch_info, "index") else -1
                        if idx == 0:
                            ch_settings = ch_info.settings if hasattr(ch_info, "settings") else None
                            if ch_settings:
                                ch_name_val = ch_settings.name if hasattr(ch_settings, "name") else ""
                                ch_psk_val = ch_settings.psk if hasattr(ch_settings, "psk") else ""
                                ch_uplink_val = ch_settings.uplink_enabled if hasattr(ch_settings, "uplink_enabled") else True
                                ch_downlink_val = ch_settings.downlink_enabled if hasattr(ch_settings, "downlink_enabled") else True

                                self.after(0, lambda: self.ch_name.set(ch_name_val))
                                # Определяем тип PSK
                                if ch_psk_val == b'\x01' or ch_psk_val == "AQ==":
                                    self.after(0, lambda: self.ch_psk_type.set(PSK_TYPES[0]))
                                elif ch_psk_val == b'' or ch_psk_val == "":
                                    self.after(0, lambda: self.ch_psk_type.set(PSK_TYPES[1]))
                                else:
                                    self.after(0, lambda: self.ch_psk_type.set(PSK_TYPES[2]))
                                    self.after(0, lambda: self.ch_psk_custom.set(str(ch_psk_val)))
                                self.after(0, lambda: self.ch_uplink.set(ch_uplink_val))
                                self.after(0, lambda: self.ch_downlink.set(ch_downlink_val))
                            break

                self._log("✅ Конфигурация прочитана")

            except Exception as e:
                self._log(f"⚠️ Ошибка чтения конфигурации: {e}")

        threading.Thread(target=_do_read, daemon=True).start()

    # ══════════════════════════════════════════════════════════════════════
    #  ПРИМЕНЕНИЕ НАСТРОЕК (ПРАВИЛО 1: sleep(1.5), ПРАВИЛО 2: threading)
    # ══════════════════════════════════════════════════════════════════════

    def _apply_all(self):
        """Применяет все настройки к устройству."""
        if not self.connected or not self.interface:
            self._log("❌ Устройство не подключено")
            return

        if self.is_applying:
            self._log("⏳ Настройки уже применяются, подождите...")
            return

        self.is_applying = True
        self.after(0, lambda: self.btn_apply.configure(state="disabled", text="⏳ Применение..."))
        self.after(0, lambda: self._set_status("⏳ Запись...", C_WARN))

        def _do_apply():
            try:
                self._log("═══ Начало применения настроек ═══")

                # ─── 1. Имя узла ──────────────────────────────────────
                name = self.node_name.get().strip()
                if name:
                    self._log(f"📝 Установка имени узла: {name}")
                    try:
                        self.interface.setOwner(long_name=name)
                        time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                        self._log("✅ Имя узла установлено")
                    except Exception as e:
                        self._log(f"⚠️ Ошибка имени узла: {e}")

                # ─── 2. Настройки LoRa ────────────────────────────────
                self._log("📡 Настройка LoRa...")
                try:
                    lora_config = {}
                    region_str = self.lora_region.get()
                    if region_str and region_str != "UNSET":
                        lora_config["region"] = region_str

                    modem_str = self.lora_modem_preset.get()
                    if modem_str:
                        lora_config["modem_preset"] = modem_str

                    hop = self.lora_hop_limit.get().strip()
                    if hop:
                        lora_config["hop_limit"] = int(hop)

                    tx = self.lora_tx_power.get().strip()
                    if tx:
                        lora_config["tx_power"] = int(tx)

                    if lora_config:
                        self._log(f"  → Отправка LoRa конфига: {lora_config}")
                        self.interface.sendConfig(lora_config)
                        time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                        self._log("✅ LoRa конфигурация применена")
                except Exception as e:
                    self._log(f"⚠️ Ошибка LoRa: {e}")

                # ─── 3. Роль устройства ───────────────────────────────
                self._log("⚙️ Настройка роли устройства...")
                try:
                    role = self.device_role.get()
                    if role:
                        self.interface.sendConfig({"device": {"role": role}})
                        time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                        self._log(f"✅ Роль устройства: {role}")
                except Exception as e:
                    self._log(f"⚠️ Ошибка роли: {e}")

                # ─── 4. Питание / Экран ──────────────────────────────
                self._log("🔋 Настройка питания/экрана...")
                try:
                    power_config = {}
                    on_delay = self.power_on_delay.get().strip()
                    if on_delay:
                        power_config["on_battery_shutdown_after_secs"] = int(on_delay)

                    sds = self.power_sds.get().strip()
                    if sds:
                        power_config["sds_secs"] = int(sds)

                    ls = self.power_ls_secs.get().strip()
                    if ls:
                        power_config["ls_secs"] = int(ls)

                    min_wake = self.power_min_wake_secs.get().strip()
                    if min_wake:
                        power_config["min_wake_secs"] = int(min_wake)

                    screen_secs = self.screen_on_secs.get().strip()
                    if screen_secs:
                        power_config["screen_on_secs"] = int(screen_secs)

                    if power_config:
                        self.interface.sendConfig({"power": power_config})
                        time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                        self._log("✅ Питание/экран настроено")
                except Exception as e:
                    self._log(f"⚠️ Ошибка питания: {e}")

                # ─── 5. GPS / Позиция ─────────────────────────────────
                self._log("📍 Настройка GPS/позиции...")
                try:
                    pos_config = {}
                    pos_config["gps_enabled"] = self.gps_enabled.get()
                    pos_config["fixed_position"] = self.gps_fixed_position.get()

                    interval = self.gps_update_interval.get().strip()
                    if interval:
                        pos_config["position_broadcast_secs"] = int(interval)

                    rx_pin = self.gps_rx_pin.get().strip()
                    if rx_pin:
                        pos_config["rx_gpio"] = int(rx_pin)

                    tx_pin = self.gps_tx_pin.get().strip()
                    if tx_pin:
                        pos_config["tx_gpio"] = int(tx_pin)

                    self.interface.sendConfig({"position": pos_config})
                    time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                    self._log("✅ GPS/позиция настроена")
                except Exception as e:
                    self._log(f"⚠️ Ошибка GPS: {e}")

                # ─── 6. WiFi (ПРАВИЛО 3: T-Echo пропускает WiFi) ──────
                if self.device_type.get() != "T-Echo":
                    self._log("🌐 Настройка WiFi...")
                    try:
                        wifi_config = {}
                        wifi_config["wifi_ssid"] = self.wifi_ssid.get().strip()
                        wifi_config["wifi_psk"] = self.wifi_psk.get().strip()

                        self.interface.sendConfig({"network": wifi_config})
                        time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                        self._log("✅ WiFi настроен")
                    except Exception as e:
                        self._log(f"⚠️ Ошибка WiFi: {e}")
                else:
                    self._log("⏭️ T-Echo: WiFi пропущен (аппаратное ограничение)")

                # ─── 7. Канал (ПРАВИЛО 4: sendChannel с PSK) ──────────
                self._log("🔀 Настройка Primary Channel...")
                try:
                    ch_config = {}
                    ch_name_val = self.ch_name.get().strip()
                    if ch_name_val:
                        ch_config["name"] = ch_name_val

                    # PSK обработка (ПРАВИЛО 4)
                    psk_type = self.ch_psk_type.get()
                    if psk_type == PSK_TYPES[0]:
                        ch_config["psk"] = "AQ=="
                    elif psk_type == PSK_TYPES[1]:
                        ch_config["psk"] = ""
                    else:
                        custom_psk = self.ch_psk_custom.get().strip()
                        if custom_psk:
                            ch_config["psk"] = custom_psk

                    ch_config["uplink_enabled"] = self.ch_uplink.get()
                    ch_config["downlink_enabled"] = self.ch_downlink.get()

                    self._log(f"  → Канал 0: {ch_config}")
                    self.interface.sendChannel(0, ch_config)
                    time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1
                    self._log("✅ Primary Channel настроен")
                except Exception as e:
                    self._log(f"⚠️ Ошибка канала: {e}")

                # ─── 8. Модули ────────────────────────────────────────
                self._log("🧩 Настройка модулей...")
                try:
                    # Telemetry
                    telem_config = {
                        "enabled": self.module_telemetry.get(),
                    }
                    interval = self.module_telemetry_interval.get().strip()
                    if interval:
                        telem_config["device_update_interval"] = int(interval)
                    self.interface.sendConfig({"telemetry": telem_config})
                    time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1

                    # Environment
                    env_config = {
                        "enabled": self.module_environment.get(),
                    }
                    env_int = self.module_environment_interval.get().strip()
                    if env_int:
                        env_config["update_interval"] = int(env_int)
                    self.interface.sendConfig({"telemetry": env_config})
                    time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1

                    # Neighbor Info
                    neighbor_config = {
                        "enabled": self.module_neighbor_info.get(),
                    }
                    n_int = self.module_neighbor_interval.get().strip()
                    if n_int:
                        neighbor_config["update_interval"] = int(n_int)
                    self.interface.sendConfig({"neighbor_info": neighbor_config})
                    time.sleep(CONFIG_SLEEP)  # ПРАВИЛО 1

                    self._log("✅ Модули настроены")
                except Exception as e:
                    self._log(f"⚠️ Ошибка модулей: {e}")

                # ─── 9. Перезагрузка (если выбрано) ───────────────────
                if self.device_reboot.get():
                    self._log("🔄 Перезагрузка узла...")
                    try:
                        self.interface.reboot()
                        time.sleep(3)
                        self._log("✅ Узел перезагружен")
                    except Exception as e:
                        self._log(f"⚠️ Ошибка перезагрузки: {e}")

                self._log("═══ Настройки успешно применены! ═══")
                self.after(0, lambda: self._set_status("⬤ Подключено", C_SUCCESS))

            except Exception as e:
                self._log(f"❌ Критическая ошибка: {e}")
                self.after(0, lambda: self._set_status("⬤ Ошибка", C_DANGER))

            finally:
                self.is_applying = False
                self.after(0, lambda: self.btn_apply.configure(
                    state="normal", text="✅ Применить все настройки"
                ))

        # ПРАВИЛО 2: Все Serial-операции в отдельном потоке
        threading.Thread(target=_do_apply, daemon=True).start()

    # ══════════════════════════════════════════════════════════════════════
    #  СИСТЕМА ПРЕСЕТОВ (ПРАВИЛО 5)
    # ══════════════════════════════════════════════════════════════════════

    def _load_presets_file(self):
        """Загружает пресеты из JSON-файла."""
        if not os.path.exists(PRESETS_FILE):
            return {}
        try:
            with open(PRESETS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            self._log("⚠️ Ошибка чтения файла пресетов")
            return {}

    def _save_presets_file(self, data):
        """Сохраняет пресеты в JSON-файл."""
        try:
            with open(PRESETS_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except IOError as e:
            self._log(f"❌ Ошибка сохранения пресетов: {e}")

    def _refresh_presets(self):
        """Обновляет выпадающий список пресетов."""
        presets = self._load_presets_file()
        names = list(presets.keys()) if presets else ["— Нет —"]
        self.combo_preset.configure(values=names)
        if names:
            self.combo_preset.set(names[0])

    def _save_preset(self):
        """Сохраняет текущие настройки канала как пресет (ПРАВИЛО 5)."""
        name = simpledialog.askstring(
            "Сохранить пресет",
            "Введите имя пресета:",
            parent=self,
        )
        if not name or not name.strip():
            return

        name = name.strip()
        psk_type = self.ch_psk_type.get()

        preset_data = {
            "name": self.ch_name.get().strip(),
            "psk_type": psk_type,
            "psk": self.ch_psk_custom.get().strip() if psk_type == PSK_TYPES[2] else "",
            "uplink": self.ch_uplink.get(),
            "downlink": self.ch_downlink.get(),
        }

        presets = self._load_presets_file()
        presets[name] = preset_data
        self._save_presets_file(presets)
        self._refresh_presets()
        self.combo_preset.set(name)
        self._log(f"💾 Пресет '{name}' сохранён")

    def _load_preset(self):
        """Загружает выбранный пресет в поля канала (ПРАВИЛО 5)."""
        name = self.combo_preset.get()
        if name == "— Нет —" or not name:
            self._log("⚠️ Пресет не выбран")
            return

        presets = self._load_presets_file()
        if name not in presets:
            self._log(f"❌ Пресет '{name}' не найден")
            return

        data = presets[name]

        # Заполняем поля (ПРАВИЛО 5: корректное заполнение всех полей)
        self.ch_name.set(data.get("name", ""))

        psk_type = data.get("psk_type", PSK_TYPES[0])
        self.ch_psk_type.set(psk_type)

        if psk_type == PSK_TYPES[2]:
            self.ch_psk_custom.set(data.get("psk", ""))
        else:
            self.ch_psk_custom.set("")

        # Переключаем CTkSwitch методами .select() / .deselect()
        if data.get("uplink", True):
            self.chk_uplink.select()
        else:
            self.chk_uplink.deselect()

        if data.get("downlink", True):
            self.chk_downlink.select()
        else:
            self.chk_downlink.deselect()

        self._log(f"📂 Пресет '{name}' загружен")

    def _delete_preset(self):
        """Удаляет выбранный пресет."""
        name = self.combo_preset.get()
        if name == "— Нет —" or not name:
            self._log("⚠️ Пресет не выбран")
            return

        presets = self._load_presets_file()
        if name in presets:
            del presets[name]
            self._save_presets_file(presets)
            self._refresh_presets()
            self._log(f"🗑️ Пресет '{name}' удалён")

    # ══════════════════════════════════════════════════════════════════════
    #  ЗАКРЫТИЕ ПРИЛОЖЕНИЯ
    # ══════════════════════════════════════════════════════════════════════

    def _on_closing(self):
        """Обработчик закрытия окна."""
        self._disconnect()
        self.destroy()


# ══════════════════════════════════════════════════════════════════════════
#  ТОЧКА ВХОДА
# ══════════════════════════════════════════════════════════════════════════

def main():
    app = MeshtasticConfigurator()
    app.mainloop()


if __name__ == "__main__":
    main()
