# -*- coding: utf-8 -*-
"""FSM states. Dipisah dari handler supaya bisa diimpor lintas modul."""
from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class WeatherStates(StatesGroup):
    waiting_city = State()      # menunggu nama kota
    waiting_coords = State()    # menunggu "lat,lon"


class NotifStates(StatesGroup):
    waiting_city = State()      # menunggu kota untuk notifikasi
    waiting_time = State()      # menunggu jam pengiriman
    waiting_threshold = State() # menunggu ambang AQI/hujan


class AdminStates(StatesGroup):
    broadcast = State()
