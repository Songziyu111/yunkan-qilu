# -*- coding: utf-8 -*-
"""Vercel Python 入口：/api/benchmark → Flask 应用（WSGI）"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402,F401  WSGI 入口
