"""Детектор ценников: MobileNetV3-Small + лёгкая FPN, выход со страйдом 8.

Выход сети: [B, 5, H/8, W/8]: вероятность центра ценника и расстояния до
левого/верхнего/правого/нижнего края в пикселях входа.
"""
import timm
import torch
import torch.nn as nn
import torch.nn.functional as F


def conv(i, o, k=3, g=1):
    return nn.Sequential(nn.Conv2d(i, o, k, padding=k // 2, groups=g, bias=False), nn.BatchNorm2d(o), nn.Hardswish())


def dw(i, o, k=5):
    return nn.Sequential(conv(i, i, k, i), conv(i, o, 1))


class TagDetector(nn.Module):
    def __init__(self, ch=64, weights=None):
        super().__init__()
        self.body = timm.create_model("mobilenetv3_small_100", features_only=True, out_indices=(2, 3, 4), pretrained=False)
        if weights:
            from safetensors.torch import load_file
            self.body.load_state_dict(load_file(weights), strict=False)
        c3, c4, c5 = self.body.feature_info.channels()
        self.l3, self.l4, self.l5 = conv(c3, ch, 1), conv(c4, ch, 1), conv(c5, ch, 1)
        self.m4, self.m3 = dw(ch, ch), dw(ch, ch)
        self.heat = nn.Sequential(dw(ch, ch), nn.Conv2d(ch, 1, 1))
        self.box = nn.Sequential(dw(ch, ch), nn.Conv2d(ch, 4, 1))
        nn.init.constant_(self.heat[-1].bias, -4.0)
        nn.init.constant_(self.box[-1].bias, 1.0)

    def forward(self, x):
        c3, c4, c5 = self.body(x)
        p4 = self.m4(self.l4(c4) + F.interpolate(self.l5(c5), scale_factor=2.0, mode="nearest"))
        p3 = self.m3(self.l3(c3) + F.interpolate(p4, scale_factor=2.0, mode="nearest"))
        return torch.cat([self.heat(p3), self.box(p3)], 1)


class Exported(nn.Module):
    """То же с декодированием: вход RGB 0..255, выход уже в вероятностях и пикселях."""

    def __init__(self, net):
        super().__init__()
        self.net = net
        self.register_buffer("mean", torch.tensor([123.675, 116.28, 103.53]).view(1, 3, 1, 1))
        self.register_buffer("std", torch.tensor([58.395, 57.12, 57.375]).view(1, 3, 1, 1))

    def forward(self, x):
        out = self.net((x - self.mean) / self.std)
        heat = out[:, :1].sigmoid()
        peak = (F.max_pool2d(heat, 3, 1, 1) == heat).float()
        return torch.cat([heat * peak, out[:, 1:].clamp(-4, 7).exp() * 4.0], 1)
