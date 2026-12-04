import argparse
import json
import math
import os
import time
import xml.etree.ElementTree as ET
from io import BytesIO
from typing import List, Tuple, Dict, Any, Optional

import requests
from PIL import Image, ImageDraw, ImageFont

TILE_SIZE = 256
EARTH_RADIUS_M = 6378137.0


class ImageSizeLimitError(ValueError):
    def __init__(self, width: int, height: int, max_size: int, zoom: int, best_zoom: int):
        self.width = width
        self.height = height
        self.max_size = max_size
        self.zoom = zoom
        self.best_zoom = best_zoom
        super().__init__("The generated image exceeds the configured size limit.")


def load_config(config_path: str) -> Dict[str, Any]:
    if not os.path.exists(config_path):
        raise FileNotFoundError(f"Nie znaleziono pliku konfiguracyjnego: {config_path}")
    with open(config_path, "r", encoding="utf-8") as f:
        return json.load(f)


def parse_gpx(gpx_path: str) -> List[Tuple[float, float]]:
    if not os.path.exists(gpx_path):
        raise FileNotFoundError(f"Nie znaleziono pliku GPX: {gpx_path}")
    tree = ET.parse(gpx_path)
    root = tree.getroot()

    points: List[Tuple[float, float]] = []
    for elem in root.iter():
        if elem.tag.endswith("trkpt") or elem.tag.endswith("rtept"):
            lat = float(elem.attrib["lat"])
            lon = float(elem.attrib["lon"])
            if not points or (abs(points[-1][0] - lat) > 1e-8 or abs(points[-1][1] - lon) > 1e-8):
                points.append((lat, lon))
    if len(points) < 2:
        raise ValueError("Plik GPX zawiera za mało punktów do wyrysowania trasy.")
    return points


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def latlon_to_global_px(lat: float, lon: float, zoom: int) -> Tuple[float, float]:
    lat_rad = math.radians(max(min(lat, 85.05112878), -85.05112878))
    n = 2.0 ** zoom
    x = (lon + 180.0) / 360.0 * n * TILE_SIZE
    y = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n * TILE_SIZE
    return x, y


def compute_canvas_bounds(
    points: List[Tuple[float, float]], zoom: int, padding: int
) -> Tuple[int, int, int, int]:
    px_coords = [latlon_to_global_px(lat, lon, zoom) for lat, lon in points]
    xs = [p[0] for p in px_coords]
    ys = [p[1] for p in px_coords]
    min_x = int(math.floor(min(xs))) - padding
    max_x = int(math.ceil(max(xs))) + padding
    min_y = int(math.floor(min(ys))) - padding
    max_y = int(math.ceil(max(ys))) + padding
    return min_x, min_y, max_x - min_x, max_y - min_y


def suggest_zoom(points: List[Tuple[float, float]], start_zoom: int, padding: int, max_size: int) -> int:
    for z in range(start_zoom - 1, 0, -1):
        _, _, w, h = compute_canvas_bounds(points, z, padding)
        if w <= max_size and h <= max_size:
            return z
    return 1


def get_tile(z: int, x: int, y: int, cfg: Dict[str, Any]) -> Image.Image:
    max_tile = 2 ** z
    if y < 0 or y >= max_tile:
        return Image.new("RGBA", (TILE_SIZE, TILE_SIZE), (242, 239, 233, 255))
    x_wrapped = x % max_tile

    cache_dir = cfg.get("cache_dir", "tile_cache")
    ttl_days = cfg.get("cache_ttl_days", 100)
    tile_path = os.path.join(cache_dir, str(z), str(x_wrapped), f"{y}.png")

    now = time.time()
    if os.path.exists(tile_path):
        age_days = (now - os.path.getmtime(tile_path)) / 86400.0
        if age_days <= ttl_days:
            try:
                with Image.open(tile_path) as im:
                    return im.convert("RGBA")
            except Exception:
                pass

    os.makedirs(os.path.dirname(tile_path), exist_ok=True)
    url = cfg["tile_server_url"].format(z=z, x=x_wrapped, y=y)
    headers = {"User-Agent": cfg.get("user_agent", "GPXRouteMapper/1.0")}
    delay = cfg.get("request_delay_sec", 0.15)
    if delay > 0:
        time.sleep(delay)

    resp = requests.get(url, headers=headers, timeout=15)
    resp.raise_for_status()
    img = Image.open(BytesIO(resp.content)).convert("RGBA")
    img.save(tile_path, "PNG")
    return img


def build_base_map(
    min_x: int, min_y: int, width: int, height: int, zoom: int, cfg: Dict[str, Any]
) -> Image.Image:
    canvas = Image.new("RGBA", (width, height), (242, 239, 233, 255))
    start_tx = int(math.floor(min_x / TILE_SIZE))
    end_tx = int(math.floor((min_x + width - 1) / TILE_SIZE))
    start_ty = int(math.floor(min_y / TILE_SIZE))
    end_ty = int(math.floor((min_y + height - 1) / TILE_SIZE))

    total_tiles = (end_tx - start_tx + 1) * (end_ty - start_ty + 1)
    print(f"Składanie mapy z {total_tiles} kafelków (zoom={zoom})...")

    for tx in range(start_tx, end_tx + 1):
        for ty in range(start_ty, end_ty + 1):
            tile_img = get_tile(zoom, tx, ty, cfg)
            paste_x = tx * TILE_SIZE - min_x
            paste_y = ty * TILE_SIZE - min_y
            canvas.paste(tile_img, (paste_x, paste_y))

    return canvas


def build_route_metrics(points: List[Tuple[float, float]]) -> Tuple[List[float], List[Tuple[float, float]]]:
    cum_dist = [0.0]
    lat0 = sum(p[0] for p in points) / len(points)
    lon0 = sum(p[1] for p in points) / len(points)
    m_per_deg_lat = 111132.92
    m_per_deg_lon = 111412.84 * math.cos(math.radians(lat0))

    local_m = [((points[0][1] - lon0) * m_per_deg_lon, (points[0][0] - lat0) * m_per_deg_lat)]
    for i in range(1, len(points)):
        d = haversine_m(points[i - 1][0], points[i - 1][1], points[i][0], points[i][1])
        cum_dist.append(cum_dist[-1] + d)
        lx = (points[i][1] - lon0) * m_per_deg_lon
        ly = (points[i][0] - lat0) * m_per_deg_lat
        local_m.append((lx, ly))
    return cum_dist, local_m


def interpolate_at_distance(
    points: List[Tuple[float, float]], cum_dist: List[float], target_d: float
) -> Tuple[float, float, float]:
    total = cum_dist[-1]
    target_d = max(0.0, min(total, target_d))

    idx = 0
    for i in range(len(cum_dist) - 1):
        if cum_dist[i] <= target_d <= cum_dist[i + 1]:
            idx = i
            break
    else:
        idx = len(cum_dist) - 2

    d0, d1 = cum_dist[idx], cum_dist[idx + 1]
    seg_len = d1 - d0
    t = 0.0 if seg_len < 1e-6 else (target_d - d0) / seg_len

    lat1, lon1 = points[idx]
    lat2, lon2 = points[idx + 1]
    lat = lat1 + t * (lat2 - lat1)
    lon = lon1 + t * (lon2 - lon1)

    dx = (lon2 - lon1) * math.cos(math.radians(lat))
    dy = -(lat2 - lat1)
    angle_rad = math.atan2(dy, dx)
    return lat, lon, angle_rad


def segments_intersect(
    p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float], p4: Tuple[float, float]
) -> Tuple[bool, float, float]:
    x1, y1 = p1
    x2, y2 = p2
    x3, y3 = p3
    x4, y4 = p4
    denom = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(denom) < 1e-9:
        return False, 0.0, 0.0
    t = ((x1 - x3) * (y3 - y4) - (y1 - y3) * (x3 - x4)) / denom
    u = -((x1 - x2) * (y1 - y3) - (y1 - y2) * (x1 - x3)) / denom
    if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
        return True, t, u
    return False, 0.0, 0.0


def point_to_segment_dist(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float
) -> Tuple[float, float]:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-9:
        return math.hypot(px - x1, py - y1), 0.0
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    proj_x = x1 + t * dx
    proj_y = y1 + t * dy
    return math.hypot(px - proj_x, py - proj_y), t


def segment_to_segment_min_dist(
    p1: Tuple[float, float], p2: Tuple[float, float], p3: Tuple[float, float], p4: Tuple[float, float]
) -> Tuple[float, float, float]:
    d1, u1 = point_to_segment_dist(p1[0], p1[1], p3[0], p3[1], p4[0], p4[1])
    d2, u2 = point_to_segment_dist(p2[0], p2[1], p3[0], p3[1], p4[0], p4[1])
    d3, t3 = point_to_segment_dist(p3[0], p3[1], p1[0], p1[1], p2[0], p2[1])
    d4, t4 = point_to_segment_dist(p4[0], p4[1], p1[0], p1[1], p2[0], p2[1])

    candidates = [
        (d1, 0.0, u1),
        (d2, 1.0, u2),
        (d3, t3, 0.0),
        (d4, t4, 1.0),
    ]
    return min(candidates, key=lambda item: item[0])


def detect_junction_distances(
    local_m: List[Tuple[float, float]], cum_dist: List[float], near_miss_m: float
) -> List[float]:
    n_seg = len(local_m) - 1
    raw_events: List[float] = []

    for i in range(n_seg):
        d_i0, d_i1 = cum_dist[i], cum_dist[i + 1]
        for j in range(i + 2, n_seg):
            if abs(cum_dist[j] - d_i1) < 60.0:
                continue

            inter, t, u = segments_intersect(local_m[i], local_m[i + 1], local_m[j], local_m[j + 1])
            if inter:
                raw_events.append(d_i0 + t * (d_i1 - d_i0))
                raw_events.append(cum_dist[j] + u * (cum_dist[j + 1] - cum_dist[j]))
            else:
                dist, t_min, u_min = segment_to_segment_min_dist(
                    local_m[i], local_m[i + 1], local_m[j], local_m[j + 1]
                )
                if dist <= near_miss_m:
                    raw_events.append(d_i0 + t_min * (d_i1 - d_i0))
                    raw_events.append(cum_dist[j] + u_min * (cum_dist[j + 1] - cum_dist[j]))

    raw_events.sort()
    merged: List[float] = []
    for d in raw_events:
        if not merged or abs(d - merged[-1]) > 35.0:
            merged.append(d)
    return merged


def compute_turn_angles(local_m: List[Tuple[float, float]], cum_dist: List[float]) -> List[Tuple[float, float]]:
    turns: List[Tuple[float, float]] = []
    for i in range(1, len(local_m) - 1):
        v1x = local_m[i][0] - local_m[i - 1][0]
        v1y = local_m[i][1] - local_m[i - 1][1]
        v2x = local_m[i + 1][0] - local_m[i][0]
        v2y = local_m[i + 1][1] - local_m[i][1]
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < 1.0 or l2 < 1.0:
            continue
        dot = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (l1 * l2)))
        angle_deg = math.degrees(math.acos(dot))
        if angle_deg > 40.0:
            turns.append((cum_dist[i], angle_deg))
    return turns


def plan_arrow_distances(
    total_dist_m: float,
    junctions: List[float],
    turns: List[Tuple[float, float]],
    km_distances: List[float],
    offset_m: float,
    arrows_per_km: float,
) -> List[float]:
    junction_arrows: List[float] = []
    for j_dist in junctions:
        for candidate in (j_dist - offset_m, j_dist + offset_m):
            if 15.0 < candidate < total_dist_m - 15.0:
                if all(abs(candidate - jd) >= offset_m * 0.75 for jd in junctions):
                    junction_arrows.append(candidate)

    junction_arrows.sort()
    filtered_junction_arrows: List[float] = []
    for d in junction_arrows:
        if not filtered_junction_arrows or abs(d - filtered_junction_arrows[-1]) >= 25.0:
            filtered_junction_arrows.append(d)

    all_arrows = list(filtered_junction_arrows)

    if arrows_per_km > 0:
        step_m = 1000.0 / arrows_per_km
        cur = step_m * 0.5
        while cur < total_dist_m - 20.0:
            safe_d = cur
            for shift in [0.0, 20.0, -20.0, 40.0, -40.0, 65.0, -65.0]:
                test_d = cur + shift
                if not (20.0 < test_d < total_dist_m - 20.0):
                    continue
                near_junction = any(abs(test_d - jd) < offset_m * 0.85 for jd in junctions)
                near_turn = any(abs(test_d - td) < 25.0 for td, _ in turns)
                near_km = any(abs(test_d - kd) < 35.0 for kd in km_distances)
                near_other = any(abs(test_d - ad) < 40.0 for ad in all_arrows)
                if not (near_junction or near_turn or near_km or near_other):
                    safe_d = test_d
                    all_arrows.append(safe_d)
                    break
            cur += step_m

    all_arrows.sort()
    return all_arrows


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        "arialbd.ttf" if bold else "arial.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except Exception:
            continue
    return ImageFont.load_default()


def draw_arrow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    angle_rad: float,
    size: float,
    fill_color: str,
    outline_color: str,
    outline_w: int,
) -> None:
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)

    def rot(lx: float, ly: float) -> Tuple[float, float]:
        return cx + lx * cos_a - ly * sin_a, cy + lx * sin_a + ly * cos_a

    tip = rot(size * 0.65, 0.0)
    left_wing = rot(-size * 0.55, -size * 0.48)
    notch = rot(-size * 0.25, 0.0)
    right_wing = rot(-size * 0.55, size * 0.48)

    poly = [tip, left_wing, notch, right_wing]
    draw.polygon(poly, fill=fill_color, outline=outline_color)
    if outline_w > 1:
        draw.line(poly + [tip], fill=outline_color, width=outline_w, joint="curve")


def draw_km_marker(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    label: str,
    radius: float,
    bg_color: str,
    border_color: str,
    border_w: float,
    text_color: str,
    font: ImageFont.ImageFont,
) -> None:
    bbox_circle = [cx - radius, cy - radius, cx + radius, cy + radius]
    draw.ellipse(bbox_circle, fill=bg_color, outline=border_color, width=max(1, int(round(border_w))))

    tb = draw.textbbox((0, 0), label, font=font)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    draw.text((cx - tw / 2.0 - tb[0], cy - th / 2.0 - tb[1]), label, fill=text_color, font=font)


def draw_badge(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    text: str,
    bg_color: str,
    border_color: str,
    text_color: str,
    font: ImageFont.ImageFont,
    scale: int,
    offset_y: float = 0.0,
) -> None:
    dot_r = 5 * scale
    draw.ellipse(
        [cx - dot_r, cy - dot_r, cx + dot_r, cy + dot_r],
        fill=bg_color,
        outline=border_color,
        width=max(1, 2 * scale),
    )

    tb = draw.textbbox((0, 0), text, font=font)
    tw = tb[2] - tb[0]
    th = tb[3] - tb[1]
    pad_x = 8 * scale
    pad_y = 5 * scale

    box_w = tw + 2 * pad_x
    box_h = th + 2 * pad_y
    bx0 = cx - box_w / 2.0
    by0 = cy - dot_r - 6 * scale - box_h + offset_y
    bx1 = bx0 + box_w
    by1 = by0 + box_h

    draw.rounded_rectangle(
        [bx0, by0, bx1, by1],
        radius=6 * scale,
        fill=bg_color,
        outline=border_color,
        width=max(1, 2 * scale),
    )
    draw.text((bx0 + pad_x - tb[0], by0 + pad_y - tb[1]), text, fill=text_color, font=font)


def render_overlay(
    points: List[Tuple[float, float]],
    cum_dist: List[float],
    arrow_distances: List[float],
    km_distances: List[Tuple[float, str]],
    min_x: int,
    min_y: int,
    width: int,
    height: int,
    zoom: int,
    arrow_size: int,
    cfg: Dict[str, Any],
) -> Image.Image:
    scale = max(1, int(cfg.get("antialias_scale", 3)))
    hi_w, hi_h = width * scale, height * scale
    overlay = Image.new("RGBA", (hi_w, hi_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    route_px = [
        ((latlon_to_global_px(lat, lon, zoom)[0] - min_x) * scale, (latlon_to_global_px(lat, lon, zoom)[1] - min_y) * scale)
        for lat, lon in points
    ]

    line_w = int(round(cfg.get("route_width", 5) * scale))
    outline_w = int(round(cfg.get("route_outline_width", 2) * scale))

    if outline_w > 0:
        draw.line(
            route_px,
            fill=cfg.get("route_outline_color", "#FFFFFF"),
            width=line_w + 2 * outline_w,
            joint="curve",
        )
    draw.line(
        route_px,
        fill=cfg.get("route_color", "#E52421"),
        width=line_w,
        joint="curve",
    )

    for ad in arrow_distances:
        lat, lon, angle = interpolate_at_distance(points, cum_dist, ad)
        gx, gy = latlon_to_global_px(lat, lon, zoom)
        cx, cy = (gx - min_x) * scale, (gy - min_y) * scale
        draw_arrow(
            draw=draw,
            cx=cx,
            cy=cy,
            angle_rad=angle,
            size=arrow_size * scale,
            fill_color=cfg.get("arrow_color", "#B81414"),
            outline_color=cfg.get("arrow_outline_color", "#FFFFFF"),
            outline_w=max(1, int(round(1.5 * scale))),
        )

    km_radius = cfg.get("km_marker_radius", 13) * scale
    km_border_w = cfg.get("km_marker_border_width", 2.5) * scale
    km_font = load_font(int(round(cfg.get("km_font_size", 12) * scale)), bold=True)

    for kd, label in km_distances:
        lat, lon, _ = interpolate_at_distance(points, cum_dist, kd)
        gx, gy = latlon_to_global_px(lat, lon, zoom)
        cx, cy = (gx - min_x) * scale, (gy - min_y) * scale
        draw_km_marker(
            draw=draw,
            cx=cx,
            cy=cy,
            label=label,
            radius=km_radius,
            bg_color=cfg.get("km_marker_bg", "#FFFFFF"),
            border_color=cfg.get("km_marker_border", "#E52421"),
            border_w=km_border_w,
            text_color=cfg.get("km_marker_text", "#1A1A1A"),
            font=km_font,
        )

    start_gx, start_gy = latlon_to_global_px(points[0][0], points[0][1], zoom)
    end_gx, end_gy = latlon_to_global_px(points[-1][0], points[-1][1], zoom)
    sx, sy = (start_gx - min_x) * scale, (start_gy - min_y) * scale
    ex, ey = (end_gx - min_x) * scale, (end_gy - min_y) * scale

    dist_px = math.hypot(ex - sx, ey - sy) / scale
    merge_thresh = cfg.get("start_finish_merge_px", 55)
    badge_font = load_font(int(round(cfg.get("badge_font_size", 13) * scale)), bold=True)

    if dist_px < merge_thresh:
        mx, my = (sx + ex) / 2.0, (sy + ey) / 2.0
        draw_badge(
            draw=draw,
            cx=mx,
            cy=my,
            text="START / META",
            bg_color=cfg.get("start_finish_merged_bg", "#1E293B"),
            border_color="#FFFFFF",
            text_color="#FFFFFF",
            font=badge_font,
            scale=scale,
        )
    else:
        draw_badge(
            draw=draw,
            cx=sx,
            cy=sy,
            text="START",
            bg_color=cfg.get("start_bg", "#15803D"),
            border_color="#FFFFFF",
            text_color="#FFFFFF",
            font=badge_font,
            scale=scale,
        )
        draw_badge(
            draw=draw,
            cx=ex,
            cy=ey,
            text="META",
            bg_color=cfg.get("finish_bg", "#111827"),
            border_color="#FFFFFF",
            text_color="#FFFFFF",
            font=badge_font,
            scale=scale,
        )

    if scale > 1:
        overlay = overlay.resize((width, height), Image.Resampling.LANCZOS)
    return overlay


def generate_map(
    gpx_path: str,
    cfg: Dict[str, Any],
    output_path: str,
    zoom_override: Optional[int] = None,
    padding_override: Optional[int] = None,
    arrow_size_override: Optional[int] = None,
) -> str:
    zoom = zoom_override if zoom_override is not None else int(cfg.get("default_zoom", 15))
    arrow_size = (
        arrow_size_override if arrow_size_override is not None else int(cfg.get("default_arrow_size", 18))
    )
    padding = padding_override if padding_override is not None else int(cfg.get("padding_px", 120))
    max_size = int(cfg.get("max_image_size_px", 6000))

    points = parse_gpx(gpx_path)
    cum_dist, local_m = build_route_metrics(points)
    total_dist_m = cum_dist[-1]
    print(f"Wczytano trasę: {len(points)} punktów, całkowity dystans: {total_dist_m / 1000.0:.2f} km")

    min_x, min_y, width, height = compute_canvas_bounds(points, zoom, padding)
    print(f"Docelowy rozmiar obrazu (z paddingiem): {width}x{height} px")

    if width > max_size or height > max_size:
        best_zoom = suggest_zoom(points, zoom, padding, max_size)
        print(
            f"OSTRZEŻENIE: Wyliczony rozmiar obrazu ({width}x{height} px) przekracza dopuszczalny limit "
            f"{max_size}x{max_size} px dla zoom={zoom}."
        )
        raise ImageSizeLimitError(width, height, max_size, zoom, best_zoom)

    km_step_m = float(cfg.get("km_marker_interval_km", 1.0)) * 1000.0
    km_distances: List[Tuple[float, str]] = []
    if km_step_m > 0:
        d = km_step_m
        while d < total_dist_m - 150.0:
            km_val = d / 1000.0
            label = f"{int(round(km_val))}" if abs(km_val - round(km_val)) < 1e-3 else f"{km_val:.1f}"
            km_distances.append((d, label))
            d += km_step_m

    near_miss_m = float(cfg.get("near_miss_threshold_m", 18.0))
    junction_offset_m = float(cfg.get("junction_arrow_offset_m", 50.0))
    arrows_per_km = float(cfg.get("arrows_per_km", 1.0))

    junctions = detect_junction_distances(local_m, cum_dist, near_miss_m)
    turns = compute_turn_angles(local_m, cum_dist)
    arrow_distances = plan_arrow_distances(
        total_dist_m=total_dist_m,
        junctions=junctions,
        turns=turns,
        km_distances=[kd for kd, _ in km_distances],
        offset_m=junction_offset_m,
        arrows_per_km=arrows_per_km,
    )

    print(f"Wykryto węzły krytyczne (skrzyżowania / zbliżenia): {len(junctions)}")
    print(f"Rozmieszczono strzałki kierunku: {len(arrow_distances)}")

    base_map = build_base_map(min_x, min_y, width, height, zoom, cfg)
    overlay = render_overlay(
        points=points,
        cum_dist=cum_dist,
        arrow_distances=arrow_distances,
        km_distances=km_distances,
        min_x=min_x,
        min_y=min_y,
        width=width,
        height=height,
        zoom=zoom,
        arrow_size=arrow_size,
        cfg=cfg,
    )

    final_img = Image.alpha_composite(base_map, overlay)

    if output_path.lower().endswith((".jpg", ".jpeg")):
        jpg_quality = int(cfg.get("jpg_quality", 90))
        final_img = final_img.convert("RGB")
        final_img.save(output_path, "JPEG", quality=jpg_quality, optimize=True)
    else:
        final_img.save(output_path, "PNG")

    print(f"Zapisano gotową mapę: {output_path}")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generator mapy trasy GPX na bazie OpenStreetMap.")
    parser.add_argument("--gpx", required=True, help="Ścieżka do pliku GPX")
    parser.add_argument("--zoom", type=int, default=None, help="Poziom przybliżenia mapy (np. 14, 15)")
    parser.add_argument("--padding", type=int, default=None, help="Padding od brzegu mapy w px (z config.json)")
    parser.add_argument("--arrow-size", type=int, default=None, help="Rozmiar strzałek kierunku w px")
    parser.add_argument("--output", default=None, help="Nazwa pliku wyjściowego (.jpg lub .png)")
    parser.add_argument("--config", default="config.json", help="Ścieżka do pliku konfiguracyjnego JSON")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.output:
        output_path = args.output
    else:
        base_name = os.path.splitext(os.path.basename(args.gpx))[0]
        default_ext = cfg.get("output_format", "jpg").lower().lstrip(".")
        output_path = f"{base_name}.{default_ext}"

    try:
        generate_map(
            gpx_path=args.gpx,
            cfg=cfg,
            output_path=output_path,
            zoom_override=args.zoom,
            padding_override=args.padding,
            arrow_size_override=args.arrow_size,
        )
    except ImageSizeLimitError as error:
        print(
            f"Obraz nie został wygenerowany. Użyj parametru: --zoom {error.best_zoom}"
        )


if __name__ == "__main__":
    main()
