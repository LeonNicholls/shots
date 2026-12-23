"""Set-agnostic walk planning and camera-path safety helpers in director_setup.py.

Regressions from the_salted_crock:
- shot_025/036: characters crossed a table in a straight line (no generic routing).
- shot_002: an MCU "dolly_in" flew 3.3 m across the room and passed ~0.3 m from the walking subject's neck.

Run: python3 -m unittest tests/python/test_walk_and_camera_paths.py
"""

import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "blender"))

import director_setup as ds  # noqa: E402

ROOM = (-3.2, 3.2, -3.6, 3.6)
# Pawn-shop counter centred at (0, -1.35), ~1.4 m x 0.8 m, flanked by two chairs.
COUNTER = {"x_min": -0.70, "x_max": 0.70, "y_min": -1.75, "y_max": -0.95}
CHAIR_W = {"x_min": -1.06, "x_max": -0.66, "y_min": -1.72, "y_max": -1.20}
CHAIR_E = {"x_min": 0.66, "x_max": 1.06, "y_min": -1.72, "y_max": -1.20}
OBSTACLES = [COUNTER, CHAIR_W, CHAIR_E]


def _path_clear_of(path, box, margin):
    for a, b in zip(path, path[1:]):
        for i in range(51):
            t = i / 50
            x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            if box["x_min"] - margin < x < box["x_max"] + margin and box["y_min"] - margin < y < box["y_max"] + margin:
                return False
    return True


class TestPlanWalkPath(unittest.TestCase):
    def test_open_floor_walk_is_straight(self):
        path = ds.plan_walk_path((-1.75, 0.5), (1.75, 0.5), OBSTACLES, ROOM)
        self.assertEqual(path, [(-1.75, 0.5), (1.75, 0.5)])

    def test_walk_across_counter_routes_around_it(self):
        # East side of the counter -> west side, straight line would cut through the counter.
        origin, dest = (1.0, -2.2), (-1.0, -2.2)
        self.assertFalse(_path_clear_of([origin, (0.0, -1.35), dest], COUNTER, 0.0))  # sanity: detour needed via centre
        path = ds.plan_walk_path((1.3, -1.35), (-1.3, -1.35), OBSTACLES, ROOM)
        self.assertGreater(len(path), 2, "expected waypoints around the counter")
        self.assertEqual(path[0], (1.3, -1.35))
        self.assertEqual(path[-1], (-1.3, -1.35))
        self.assertTrue(_path_clear_of(path[1:-1] if len(path) > 3 else path, COUNTER, 0.15))

    def test_endpoint_inside_chair_clearance_still_routes(self):
        # Standing spot right behind the east chair (inside its body-radius clearance) to the west floor zone.
        path = ds.plan_walk_path((1.15, -1.49), (-1.75, 0.5), OBSTACLES, ROOM)
        self.assertEqual(path[0], (1.15, -1.49))
        self.assertEqual(path[-1], (-1.75, 0.5))
        self.assertTrue(_path_clear_of(path, COUNTER, 0.05))

    def test_unreachable_destination_falls_back_to_straight_segment(self):
        wall = {"x_min": -0.1, "x_max": 0.1, "y_min": -10, "y_max": 10}
        self.assertEqual(ds.plan_walk_path((-1, 0), (1, 0), [wall], ROOM), [(-1.0, 0.0), (1.0, 0.0)])

    def test_zero_length_walk_from_inside_chair_clearance_does_not_detour(self):
        # Regression: origin == dest inside a chair's clearance produced an out-and-back detour.
        self.assertEqual(ds.plan_walk_path((1.30, -1.51), (1.30, -1.51), OBSTACLES, ROOM), [(1.30, -1.51), (1.30, -1.51)])

    def test_short_step_away_from_chair_is_straight(self):
        # Leaving a chair-side spot (inside clearance) toward open floor needs no waypoints.
        self.assertEqual(len(ds.plan_walk_path((1.30, -1.51), (1.60, -2.40), OBSTACLES, ROOM)), 2)

    def test_open_origin_does_not_take_backwards_grid_snap_jog(self):
        # Regression (shot_007 / shot_035): origin (-1.75, 0.50) snapped 3.6cm backwards to grid cell
        # (-1.78, 0.52) before walking East/South around the counter.
        tall_counter = {"x_min": -0.70, "x_max": 0.70, "y_min": -1.75, "y_max": 0.55}
        path = ds.plan_walk_path((-1.75, 0.50), (1.30, -1.51), [tall_counter, CHAIR_W, CHAIR_E], ROOM)
        first_dx = path[1][0] - path[0][0]
        self.assertGreater(first_dx, 0.05, f"expected initial step eastward toward counter, got {path[:3]}")


class TestSamplePath(unittest.TestCase):
    def test_arc_length_sampling_and_travel_yaw(self):
        path = [(0.0, 0.0), (0.0, 2.0), (2.0, 2.0)]
        p, yaw = ds.sample_path(path, 0.25)
        self.assertAlmostEqual(p[0], 0.0)
        self.assertAlmostEqual(p[1], 1.0)
        self.assertAlmostEqual(yaw, 0.0)  # walking +Y
        p, yaw = ds.sample_path(path, 0.75)
        self.assertAlmostEqual(p[0], 1.0)
        self.assertAlmostEqual(yaw, -90.0)  # walking +X
        self.assertEqual(ds.sample_path(path, 1.0)[0], (2.0, 2.0))

    def test_yaw_toward_matches_actor_convention(self):
        self.assertAlmostEqual(ds.yaw_toward_xy((0, 0), (0, 1)), 0.0)
        self.assertAlmostEqual(ds.yaw_toward_xy((0, 0), (1, 0)), -90.0)
        self.assertAlmostEqual(ds.yaw_toward_xy((0, 0), (-1, 0)), 90.0)


class TestStabilizeCameraPath(unittest.TestCase):
    # shot_002 numbers from the setup log
    SHOT_002_KFS = [
        (11, (-2.65, -1.16, 1.52), (-1.15, -1.5, 1.2)),
        (16, (-1.335, -0.2, 1.51), (-1.45, -0.5, 1.5)),
        (20, (-0.02, 0.76, 1.50), (-1.75, 0.5, 1.5)),
    ]
    SHOT_002_EYES = {11: [(-1.15, -1.5, 1.2)], 16: [(-1.45, -0.5, 1.6)], 20: [(-1.75, 0.5, 1.62)]}

    def test_flythrough_near_subject_becomes_fixed_pan_follow(self):
        new_kfs, reason = ds.stabilize_camera_path(self.SHOT_002_KFS, self.SHOT_002_EYES, "dolly_in")
        self.assertIsNotNone(reason)
        positions = {kf[1] for kf in new_kfs}
        self.assertEqual(len(positions), 1, "camera position must be fixed")
        fixed = positions.pop()
        for frame, eyes in self.SHOT_002_EYES.items():
            for eye in eyes:
                self.assertGreaterEqual(ds._dist3(fixed, eye), ds.CAMERA_MIN_ACTOR_DIST_M)
        self.assertEqual([kf[2] for kf in new_kfs], [kf[2] for kf in self.SHOT_002_KFS], "aim must still follow subject")

    def test_long_dolly_without_collision_is_still_capped(self):
        kfs = [(1, (0, -3, 1.5), (0, 0, 1.4)), (10, (3, -3, 1.5), (0, 0, 1.4))]
        _, reason = ds.stabilize_camera_path(kfs, {1: [(0, 0, 1.6)], 10: [(0, 0, 1.6)]}, "dolly_in")
        self.assertIn("permits", reason)

    def test_safe_short_push_untouched(self):
        kfs = [(1, (0, -3.0, 1.5), (0, 0, 1.4)), (10, (0, -2.6, 1.5), (0, 0, 1.4))]
        new_kfs, reason = ds.stabilize_camera_path(kfs, {1: [(0, 0, 1.6)], 10: [(0, 0, 1.6)]}, "dolly_in")
        self.assertIsNone(reason)
        self.assertEqual(new_kfs, kfs)

    def test_tracking_moves_have_no_travel_cap(self):
        self.assertIsNone(ds.max_camera_travel_for_move("tracking_pan"))
        kfs = [(1, (0, -3, 1.5), (0, 0, 1.4)), (10, (4, -3, 1.5), (4, 0, 1.4))]
        _, reason = ds.stabilize_camera_path(kfs, {1: [(0, 0, 1.6)], 10: [(4, 0, 1.6)]}, "tracking_pan")
        self.assertIsNone(reason)


class TestDerivePanDirection(unittest.TestCase):
    def test_counter_clockwise_turn_is_pan_left(self):
        # Camera at origin looking +Y, then aim swings toward -X (turning left seen from above).
        self.assertEqual(ds.derive_pan_direction((0, 0, 1.5), (0, 3, 1.4), (0, 0, 1.5), (-2, 3, 1.4)), "pan_left")

    def test_clockwise_turn_is_pan_right(self):
        self.assertEqual(ds.derive_pan_direction((0, 0, 1.5), (0, 3, 1.4), (0, 0, 1.5), (2, 3, 1.4)), "pan_right")

    def test_negligible_turn_is_none(self):
        self.assertIsNone(ds.derive_pan_direction((0, 0, 1.5), (0, 3, 1.4), (0, 0, 1.5), (0.02, 3, 1.4)))


def _project_ndc(cam, target, pt, lens_mm, sensor_w=36.0):
    fx, fy, fz = target[0] - cam[0], target[1] - cam[1], target[2] - cam[2]
    fl = math.sqrt(fx * fx + fy * fy + fz * fz)
    fx, fy, fz = fx / fl, fy / fl, fz / fl
    rx, ry, rz = fy, -fx, 0.0
    rl = math.hypot(rx, ry) or 1.0
    rx, ry = rx / rl, ry / rl
    ux = ry * fz - rz * fy
    uy = rz * fx - rx * fz
    uz = rx * fy - ry * fx
    dx, dy, dz = pt[0] - cam[0], pt[1] - cam[1], pt[2] - cam[2]
    z_depth = dx * fx + dy * fy + dz * fz
    x_cam = dx * rx + dy * ry + dz * rz
    y_cam = dx * ux + dy * uy + dz * uz
    half_w = sensor_w * 0.5
    half_h = half_w * (9.0 / 16.0)
    ndc_x = 0.5 + (x_cam * lens_mm) / (z_depth * sensor_w)
    ndc_y = 0.5 + (y_cam * lens_mm) / (z_depth * (sensor_w * 9.0 / 16.0))
    return ndc_x, ndc_y, z_depth


class TestFitWideWalkCamera(unittest.TestCase):
    def test_walker_moving_to_side_zone_stays_in_frame_at_end(self):
        # Regression (shot_002): QUENTIN walked from [-1.43, -1.52] to [-1.75, 0.50] while VESNA sat at [1.15, -1.49];
        # fixed 28mm camera at [-0.2, 2.17] clipped QUENTIN off the right edge on end_frame.
        start_pts = [(1.15, -1.49, 1.25), (-1.43, -1.52, 1.60)]
        mid_pts = [(1.15, -1.49, 1.25), (-1.66, -0.27, 1.60)]
        end_pts = [(1.15, -1.49, 1.25), (-1.75, 0.50, 1.60)]
        cam, s_ft, m_ft, e_ft, lens = ds.fit_wide_walk_camera(
            (-0.20, 2.17, 1.46), start_pts, mid_pts, end_pts, 28.0, ROOM
        )
        for frame_pts, ft in ((start_pts, s_ft), (mid_pts, m_ft), (end_pts, e_ft)):
            for pt in frame_pts:
                nx, ny, zd = _project_ndc(cam, ft, pt, lens)
                self.assertGreater(zd, 1.0)
                self.assertTrue(0.06 <= nx <= 0.94, f"eye out of horizontal frame: ndc_x={nx:.3f}")
                self.assertTrue(0.06 <= ny <= 0.94, f"eye out of vertical frame: ndc_y={ny:.3f}")

    def test_walker_rounding_table_stays_in_frame_at_midpoint_with_monotonic_pan(self):
        # Regression (shot_024): VESNA rounded the camera-side end of the counter at [0.98, 0.71] while the
        # camera panned blindly toward [-0.68, -1.00], leaving VESNA completely out of frame at midpoint.
        start_pts = [(1.15, -1.49, 1.25), (-1.15, -1.50, 1.25)]
        mid_pts = [(0.98, 0.71, 1.55), (-1.15, -1.50, 1.25)]
        end_pts = [(-1.75, 0.50, 1.60), (-1.15, -1.50, 1.25)]
        cam, s_ft, m_ft, e_ft, lens = ds.fit_wide_walk_camera(
            (0.08, 2.06, 1.28), start_pts, mid_pts, end_pts, 28.0, ROOM
        )
        for frame_pts, ft in ((start_pts, s_ft), (mid_pts, m_ft), (end_pts, e_ft)):
            for pt in frame_pts:
                nx, ny, zd = _project_ndc(cam, ft, pt, lens)
                self.assertGreater(zd, 1.0)
                self.assertTrue(0.06 <= nx <= 0.94, f"eye out of horizontal frame: ndc_x={nx:.3f}")
                self.assertTrue(0.06 <= ny <= 0.94, f"eye out of vertical frame: ndc_y={ny:.3f}")

        # Pan heading must move monotonically from start -> mid -> end (no whip left then whip right).
        def heading(ft):
            return math.atan2(ft[1] - cam[1], ft[0] - cam[0])

        h_s = heading(s_ft)
        d_mid = (heading(m_ft) - h_s + math.pi) % (2.0 * math.pi) - math.pi
        d_end = (heading(e_ft) - h_s + math.pi) % (2.0 * math.pi) - math.pi
        if d_end >= 0:
            self.assertTrue(-1e-6 <= d_mid <= d_end + 1e-6)
        else:
            self.assertTrue(d_end - 1e-6 <= d_mid <= 1e-6)

    def test_closeup_pan_shift_scales_with_focal_length(self):
        # Regression (shot_056): 0.36m pan shift on an 85mm CU at 1.35m panned VESNA to NDC 0.99.
        ft_s, cam_s = ds.compute_pan_shift_m(1.35, 85.0)
        ndc_x, _, _ = _project_ndc((0.0 - cam_s, 0.0, 1.5), (-ft_s, 1.35, 1.5), (0.0, 1.35, 1.5), 85.0)
        self.assertTrue(0.15 <= ndc_x <= 0.85, f"85mm CU pan pushed subject near edge: ndc_x={ndc_x:.3f}")
        self.assertEqual(ds.compute_pan_shift_m(3.5, 28.0), (0.36, 0.10))


class TestPartnerAimPose(unittest.TestCase):
    def test_seated_actor_pivots_and_turns_head_toward_standing_partner_beside_table(self):
        # Regression (shot_035 start frame): QUENTIN seated at (-1.15, -1.50) facing East (-82.6°)
        # while VESNA stands at (-1.75, 0.50) (+16.7°). QUENTIN must turn toward VESNA rather than staring East.
        torso_yaw, head_off, gaze_yaw = ds.compute_partner_aim_pose(
            (-1.15, -1.50), (-1.75, 0.50), -82.6, posture="sitting"
        )
        target_yaw = ds.yaw_toward_xy((-1.15, -1.50), (-1.75, 0.50))
        diff = abs((gaze_yaw - target_yaw + 180.0) % 360.0 - 180.0)
        self.assertLess(diff, 20.0, f"expected seated gaze near {target_yaw:.1f}°, got {gaze_yaw:.1f}°")
        self.assertGreater(torso_yaw, -82.6, "seated torso should pivot slightly toward side/rear standing partner")
        self.assertLessEqual(abs(head_off), 58.0)

    def test_seated_actor_across_table_keeps_chair_hips_aligned(self):
        torso_yaw, head_off, gaze_yaw = ds.compute_partner_aim_pose(
            (-1.15, -1.50), (1.15, -1.49), -82.6, posture="sitting"
        )
        self.assertAlmostEqual(torso_yaw, -82.6)
        self.assertLess(abs(head_off), 15.0)

    def test_standing_actor_faces_seated_partner(self):
        # Regression (shot_002 / shot_007 / shot_035 start frame): standing actor must face partner.
        torso_yaw, head_off, gaze_yaw = ds.compute_partner_aim_pose(
            (-1.75, 0.50), (-1.15, -1.50), 180.0, posture="standing"
        )
        target_yaw = ds.yaw_toward_xy((-1.75, 0.50), (-1.15, -1.50))
        diff = abs((gaze_yaw - target_yaw + 180.0) % 360.0 - 180.0)
        self.assertLess(diff, 2.0)


class TestSampleWalkPoseTrack(unittest.TestCase):
    def test_standing_walk_starts_and_ends_facing_partner_not_wall(self):
        # Regression (shot_002): QUENTIN starts standing at (-1.31, -1.52) facing VESNA (-86.3°),
        # walks via (-1.48, -1.48) to (-1.75, 0.50), and arrives facing VESNA (-104.4°).
        # Start frame must face -86.3° (not +76.4° into the West wall).
        path = [(-1.31, -1.52), (-1.48, -1.48), (-1.75, 0.50)]
        samples = ds.sample_walk_pose_track(
            path, start_frame=11, end_frame=20, start_yaw=-86.3, dest_yaw=-104.4,
            start_posture="standing", end_posture="standing"
        )
        by_frame = {f: (xy, yaw, frac) for f, xy, yaw, frac in samples}
        self.assertAlmostEqual(by_frame[11][1], -86.3, places=2)
        # Mid-frame (16) should align with northward travel along the West aisle (~+8.2°)
        mid_diff = abs((by_frame[16][1] - 8.2 + 180.0) % 360.0 - 180.0)
        self.assertLess(mid_diff, 15.0)
        # End frame (20) must face VESNA (-104.4°) with no step > 180°
        end_diff = abs((by_frame[20][1] - (-104.4) + 180.0) % 360.0 - 180.0)
        self.assertLess(end_diff, 1.0)
        for (_, _, y0, _), (_, _, y1, _) in zip(samples, samples[1:]):
            self.assertLessEqual(abs(y1 - y0), 180.0 + 1e-6)

    def test_walk_to_sit_starts_facing_partner_and_arrives_by_f2(self):
        # Regression (shot_035): VESNA starts standing at (-1.75, 0.50) facing QUENTIN (-143.3°),
        # walks around counter to (1.31, -1.51), and faces table/QUENTIN (+86.6°) by frame 348 (f2).
        path = [(-1.75, 0.50), (0.18, 0.32), (1.31, -1.51)]
        samples = ds.sample_walk_pose_track(
            path, start_frame=341, end_frame=350, start_yaw=-143.3, dest_yaw=86.6,
            start_posture="standing", end_posture="sitting"
        )
        by_frame = {f: (xy, yaw, frac) for f, xy, yaw, frac in samples}
        self.assertAlmostEqual(by_frame[341][1], -143.3, places=2)
        f2_diff = abs((by_frame[348][1] - 86.6 + 180.0) % 360.0 - 180.0)
        self.assertLess(f2_diff, 1.0)
        for (_, _, y0, _), (_, _, y1, _) in zip(samples, samples[1:]):
            self.assertLessEqual(abs(y1 - y0), 180.0 + 1e-6)


class TestCloseDialoguePairFraming(unittest.TestCase):
    def test_distant_two_shot_dialogue_is_rejected_for_mcu_upgrade(self):
        # Regression (shot_005): QUENTIN at (-1.75, 0.50, 1.59) and VESNA at (1.15, -1.49, 1.18) are 3.5m apart;
        # fitting both forced 20.7mm lens at 3.48m, causing LTX-2.5 to spawn a foreground clone of QUENTIN.
        res = ds.solve_close_dialogue_pair_framing(
            "2S", (-1.75, 0.50, 1.59), (1.15, -1.49, 1.18), ROOM, requested_lens=50.0
        )
        self.assertIsNone(res)

    def test_across_counter_ots_dialogue_is_rejected_when_speaker_exceeds_2m(self):
        # Regression (shot_015 / shot_016): QUENTIN and VESNA seated 2.66m apart across counter -> OTS puts
        # speaker >2.7m away and zoomed lens to 15mm. Must be rejected so it converts to 50mm MCU on speaker.
        res = ds.solve_close_dialogue_pair_framing(
            "OTS", (-1.33, -1.50, 1.18), (1.33, -1.49, 1.18), ROOM, requested_lens=50.0
        )
        self.assertIsNone(res)

    def test_close_confrontation_two_shot_fits_within_2m_at_50mm(self):
        # Regression (shot_053 climax): QUENTIN at (-1.57, 0.00, 1.59) and VESNA at (-1.57, 1.00, 1.59) stand
        # 1.0m apart; both fit cleanly with speaker <= 2.0m and lens >= 50mm.
        res = ds.solve_close_dialogue_pair_framing(
            "2S", (-1.57, 0.00, 1.59), (-1.57, 1.00, 1.59), ROOM, requested_lens=50.0
        )
        self.assertIsNotNone(res)
        cam, ft, lens = res
        self.assertGreaterEqual(lens, 50.0)
        self.assertLessEqual(ds._dist3(cam, (-1.57, 0.00, 1.59)), 2.00 + 1e-6)
        for pt in ((-1.57, 0.00, 1.59), (-1.57, 1.00, 1.59)):
            nx, ny, zd = _project_ndc(cam, ft, pt, lens)
            self.assertGreater(zd, 0.75)
            self.assertTrue(0.10 <= nx <= 0.90, f"actor outside 50mm 2S horizontal frame: {nx:.3f}")
            self.assertTrue(0.10 <= ny <= 0.90, f"actor outside 50mm 2S vertical frame: {ny:.3f}")

    def test_close_ots_fits_within_2m_at_50mm(self):
        res = ds.solve_close_dialogue_pair_framing(
            "OTS", (-0.45, 0.00, 1.58), (0.45, 0.00, 1.58), ROOM, requested_lens=50.0
        )
        self.assertIsNotNone(res)
        cam, ft, lens = res
        self.assertGreaterEqual(lens, 50.0)
        self.assertLessEqual(ds._dist3(cam, (-0.45, 0.00, 1.58)), 2.00 + 1e-6)
        for pt in ((-0.45, 0.00, 1.58), (0.45, 0.00, 1.58)):
            nx, ny, zd = _project_ndc(cam, ft, pt, lens)
            self.assertGreater(zd, 0.65)
            self.assertTrue(0.08 <= nx <= 0.92, f"actor outside 50mm OTS horizontal frame: {nx:.3f}")
            self.assertTrue(0.08 <= ny <= 0.92, f"actor outside 50mm OTS vertical frame: {ny:.3f}")

    def test_rewrite_visual_details_for_speaker_mcu_isolates_speaker(self):
        raw = (
            "Eye-level profile medium two-shot across the appraisal counter. "
            "Vesna sits composed at the counter in her unbuttoned charcoal wool trench coat. "
            "Quentin stands across from her in his burgundy velvet smoking jacket, mid-pour."
        )
        rewritten = ds.rewrite_visual_details_for_speaker_mcu(raw, "QUENTIN", ["VESNA"])
        self.assertIn("Medium close-up", rewritten)
        self.assertIn("Quentin", rewritten)
        self.assertNotIn("two-shot", rewritten.lower())
        self.assertNotIn("Vesna sits composed", rewritten)


class TestRearDeskGapAndWalkOcclusion(unittest.TestCase):
    PAWN_ROOM = (-3.38, 3.38, -3.88, 3.88)
    PAWN_COUNTER = {"name": "Counter", "kind": "surface", "x_min": -0.69, "x_max": 0.69, "y_min": -2.12, "y_max": 0.52, "z_max": 0.76}
    PAWN_REAR_DESK = {"name": "RearDesk", "kind": "surface", "x_min": -0.66, "x_max": 1.09, "y_min": 0.83, "y_max": 1.51, "z_max": 0.74}
    PAWN_CHAIR_W = {"name": "Chair_W", "kind": "chair", "x_min": -1.21, "x_max": -0.62, "y_min": -1.70, "y_max": -1.20, "z_max": 0.94}
    PAWN_CHAIR_E = {"name": "Chair_E", "kind": "chair", "x_min": 0.59, "x_max": 1.20, "y_min": -1.70, "y_max": -1.18, "z_max": 0.94}
    PAWN_CHAIR_NW = {"name": "Chair_NW", "kind": "chair", "x_min": -3.21, "x_max": -2.56, "y_min": -3.56, "y_max": -2.91, "z_max": 0.94}

    def test_classify_furniture_mesh_name_does_not_ignore_material_or_compound_words(self):
        # Regression (shot_024): Catalog_RearDesk's mesh Draw_DeskMaterial_0 was dropped because 'mat' matched 'Material'.
        self.assertEqual(ds.classify_furniture_mesh_name("Catalog_RearDesk", "Draw_DeskMaterial_0"), "surface")
        self.assertEqual(ds.classify_furniture_mesh_name("Catalog_WasteBasket", "defaultMaterial"), "surface")
        self.assertEqual(ds.classify_furniture_mesh_name("Sideboard_Root", "Sideboard_Body"), "surface")
        self.assertEqual(ds.classify_furniture_mesh_name("Bookshelf_Root", "Bookshelf_West"), "surface")
        self.assertEqual(ds.classify_furniture_mesh_name("Catalog_Safe_Main", "Safe_LP_M_SafeFrontPanel_0"), "surface")
        self.assertEqual(ds.classify_furniture_mesh_name("Catalog_Chair_E", "STEFAN CHAIR.001"), "chair")
        # True floor mats, wall trims, and tabletop items remain excluded.
        self.assertIsNone(ds.classify_furniture_mesh_name("Floor_Mat_Root", "Floor_Mat_01"))
        self.assertIsNone(ds.classify_furniture_mesh_name("Wall_South_Sill_E", "Wall_South_Sill_E"))
        self.assertIsNone(ds.classify_furniture_mesh_name("Central_Appraisal_Counter_Root", "Dinner_Plate_01"))

    def test_narrow_gap_between_counter_and_rear_desk_is_not_traversed(self):
        # 0.31m gap (Y=0.52..0.83) between appraisal counter and rear desk is narrower than human shoulders;
        # walk from East chair (1.30, -1.51) to West floor (-1.75, 0.50) must route around the open South aisle.
        obs = [self.PAWN_COUNTER, self.PAWN_REAR_DESK, self.PAWN_CHAIR_W, self.PAWN_CHAIR_E]
        path = ds.plan_walk_path((1.30, -1.51), (-1.75, 0.50), obs, self.PAWN_ROOM)
        self.assertGreater(len(path), 2)
        for i in range(41):
            pt, _ = ds.sample_path(path, i / 40.0)
            in_narrow_seam = (-0.66 <= pt[0] <= 0.69) and (0.50 <= pt[1] <= 0.85)
            self.assertFalse(in_narrow_seam, f"walker squeezed through 0.31m desk seam at {pt}")

    def test_wide_walk_camera_avoids_foreground_rear_desk_occlusion(self):
        # Regression (shot_024): initial North camera (0.17, 3.88) put RearDesk directly in front of VESNA's walk,
        # hiding her legs/floor path and causing LTX-2.5 to ghost her across the table.
        obs = [self.PAWN_COUNTER, self.PAWN_REAR_DESK, self.PAWN_CHAIR_W, self.PAWN_CHAIR_E, self.PAWN_CHAIR_NW]
        path = ds.plan_walk_path((1.30, -1.51), (-1.75, 0.50), obs, self.PAWN_ROOM)
        walk_interior = [ds.sample_path(path, i / 8.0)[0] for i in range(1, 8)]
        mid_xy = ds.sample_path(path, 0.5)[0]
        s_pts = [(-0.87, -1.46, 1.22), (1.30, -1.51, 1.58)]
        m_pts = [(-0.87, -1.46, 1.22), (mid_xy[0], mid_xy[1], 1.58)]
        e_pts = [(-0.87, -1.46, 1.22), (-1.75, 0.50, 1.58)]

        cam, s_ft, m_ft, e_ft, lens = ds.fit_wide_walk_camera(
            (0.17, 3.88, 1.42),
            s_pts,
            m_pts,
            e_pts,
            28.0,
            self.PAWN_ROOM,
            obstacle_boxes=obs,
            walker_pts=walk_interior,
            preferred_cam_xy=(0.0, -3.12),
        )
        # Camera must switch to the unobstructed South side (Y < -2.5), keeping both actors separated and visible.
        self.assertLess(cam[1], -2.5, f"expected unobstructed South camera, got {cam}")
        for min_sep, (pts, ft) in ((0.16, (s_pts, s_ft)), (0.10, (m_pts, m_ft)), (0.16, (e_pts, e_ft))):
            n0 = _project_ndc(cam, ft, pts[0], lens)
            n1 = _project_ndc(cam, ft, pts[1], lens)
            self.assertTrue(0.06 <= n0[0] <= 0.94 and 0.06 <= n1[0] <= 0.94)
            self.assertGreaterEqual(abs(n0[0] - n1[0]), min_sep, f"actors stacked horizontally: {n0[0]:.2f} vs {n1[0]:.2f}")
        # Midpoint walker's ankles/lower shins (Z=0.15m) must stay inside the vertical 16:9 frame so floor contact is visible.
        ankle_mid = _project_ndc(cam, m_ft, (mid_xy[0], mid_xy[1], 0.15), lens)
        self.assertGreaterEqual(ankle_mid[1], 0.04, f"walker lower legs/floor clipped off bottom at midpoint: {ankle_mid[1]:.3f}")


class TestChairSideWalkApproach(unittest.TestCase):
    CUSTOMS_ROOM = (-2.98, 2.98, -3.66, 3.66)
    INTERROGATION_TABLE = {
        "name": "Interrogation_Table",
        "kind": "surface",
        "x_min": -0.758,
        "x_max": 0.758,
        "y_min": -0.183,
        "y_max": 0.683,
    }
    CHAIR_DETECTIVE_NORTH = {
        "name": "Chair_Detective_North",
        "kind": "chair",
        "x_min": -0.225,
        "x_max": 0.225,
        "y_min": 0.815,
        "y_max": 1.253,
    }
    CHAIR_SUSPECT_SOUTH = {
        "name": "Chair_Suspect_South",
        "kind": "chair",
        "x_min": -0.225,
        "x_max": 0.225,
        "y_min": -0.753,
        "y_max": -0.315,
    }
    CUSTOMS_OBSTACLES = [INTERROGATION_TABLE, CHAIR_DETECTIVE_NORTH, CHAIR_SUSPECT_SOUTH]

    def _assert_path_collision_free(self, path, steps=40):
        for i in range(steps + 1):
            pt, _ = ds.sample_path(path, i / float(steps))
            hits = ds.find_furniture_collisions(pt[0], pt[1], self.CUSTOMS_OBSTACLES, posture="standing")
            self.assertEqual(hits, [], f"path collided with {[h['name'] for h in hits]} at {pt} in {path}")

    def test_unblocked_short_corner_walk_does_not_clip_table(self):
        path = ds.plan_walk_path((-1.10, 0.50), (-0.535, 1.035), self.CUSTOMS_OBSTACLES, self.CUSTOMS_ROOM)
        self.assertGreaterEqual(len(path), 3, f"expected corner waypoint around table, got {path}")
        self._assert_path_collision_free(path)

    def test_shot_010_and_050_walk_to_chair_approaches_open_west_side_not_behind_backrest(self):
        side_xy = ds.resolve_chair_side_stand_xy(
            (0.0, 1.035), 180.0, (-1.10, 0.50), self.CUSTOMS_OBSTACLES, self.CUSTOMS_ROOM
        )
        self.assertLess(side_xy[0], -0.45, f"expected West side of chair, got {side_xy}")
        self.assertTrue(0.88 <= side_xy[1] <= 1.15, f"expected beside chair seat (not behind backrest), got {side_xy}")

        path = ds.plan_walk_path((-1.10, 0.50), side_xy, self.CUSTOMS_OBSTACLES, self.CUSTOMS_ROOM)
        self.assertLess(max(p[1] for p in path), 1.20, f"walk routed behind chair backrest: {path}")
        self._assert_path_collision_free(path)

        samples = ds.sample_walk_pose_track(
            path,
            start_frame=91,
            end_frame=100,
            start_yaw=206.7,
            dest_yaw=180.0,
            start_posture="standing",
            end_posture="sitting",
        )
        by_frame = {f: (xy, yaw, frac) for f, xy, yaw, frac in samples}
        mid_xy, mid_yaw, _ = by_frame[96]
        self.assertLess(abs(mid_xy[0] - side_xy[0]), 0.05, f"expected mid_frame arrival at chair side {side_xy}, got {mid_xy}")
        self.assertLess(mid_xy[1], 1.20, f"expected mid_frame beside chair, got {mid_xy}")

        cam_xy = (-2.88, -0.71)
        self.assertLess(
            math.hypot(mid_xy[0] - cam_xy[0], mid_xy[1] - cam_xy[1]),
            math.hypot(0.0 - cam_xy[0], 1.035 - cam_xy[1]),
            "actor at mid_frame should be on camera-side of chair, not behind chair",
        )
        mid_yaw_mod = mid_yaw % 360.0
        self.assertTrue(
            175.0 <= mid_yaw_mod <= 220.0,
            f"expected mid_frame yaw turning toward chair/table (175..220 deg), got {mid_yaw_mod:.1f}",
        )

    def test_chair_side_selects_east_side_from_east_door_and_west_side_on_rise(self):
        east_xy = ds.resolve_chair_side_stand_xy(
            (0.0, 1.035), 180.0, (2.35, 0.05), self.CUSTOMS_OBSTACLES, self.CUSTOMS_ROOM
        )
        self.assertGreater(east_xy[0], 0.45, f"expected East side from door_zone, got {east_xy}")
        self.assertTrue(0.88 <= east_xy[1] <= 1.15, f"expected beside chair seat, got {east_xy}")

        origin_xy = ds.resolve_chair_side_stand_xy(
            (0.0, 1.035), 180.0, (-1.10, 0.50), self.CUSTOMS_OBSTACLES, self.CUSTOMS_ROOM
        )
        path = ds.plan_walk_path(origin_xy, (-1.10, 0.50), self.CUSTOMS_OBSTACLES, self.CUSTOMS_ROOM)
        self.assertLess(max(p[1] for p in path), 1.20, f"departure routed behind chair backrest: {path}")
        self._assert_path_collision_free(path)


class TestInterrogationRiseAndAxisFacing(unittest.TestCase):
    INTERROGATION_ROOM = (-3.2, 3.2, -3.6, 3.6)
    TABLE = {"name": "Interrogation_Table", "kind": "surface", "x_min": -0.75, "x_max": 0.75, "y_min": -0.425, "y_max": 0.425}
    CHAIR_SUSPECT = {"name": "Chair_Suspect", "kind": "chair", "x_min": -0.23, "x_max": 0.23, "y_min": -0.99, "y_max": -0.54}
    CHAIR_INTERROGATOR = {"name": "Chair_Interrogator", "kind": "chair", "x_min": -0.23, "x_max": 0.23, "y_min": 0.54, "y_max": 0.99}
    OBSTACLES = [TABLE, CHAIR_SUSPECT, CHAIR_INTERROGATOR]

    def test_resolve_zone_explicit_yaw_ignores_destination_facing_on_override(self):
        b_actor = {"zone": "standing_over_table_zone", "facing": "south"}
        self.assertAlmostEqual(
            ds.resolve_zone_explicit_yaw(b_actor, "suspect_seat_zone", 0.0, override_zone="suspect_seat_zone"),
            0.0,
        )
        self.assertAlmostEqual(
            ds.resolve_zone_explicit_yaw(b_actor, "standing_over_table_zone", 0.0, override_zone=None),
            180.0,
        )
        self.assertAlmostEqual(
            ds.resolve_zone_explicit_yaw(b_actor, "standing_over_table_zone", 0.0, override_zone="standing_over_table_zone"),
            180.0,
        )

    def test_resolve_walk_origin_beat_preserves_previous_beat_when_starting_from_same_zone(self):
        self.assertEqual(
            ds.resolve_walk_origin_beat(
                "workshop_excuse", "bare_knuckles", "suspect_seat_zone", "suspect_seat_zone", False
            ),
            "bare_knuckles",
        )
        self.assertEqual(
            ds.resolve_walk_origin_beat(
                "workshop_excuse", "bare_knuckles", "suspect_seat_zone", "suspect_seat_zone", True
            ),
            "workshop_excuse",
        )

    def test_resolve_beat_axis_partner_target_handles_zone_inheritance_and_prop(self):
        beats = {
            "workshop_excuse": {
                "beat_id": "workshop_excuse",
                "axis_of_action": {"actor_a": "COLE", "actor_b": "{interrogator_seat_zone}", "a_side": "east"},
            },
            "rear_pegs": {
                "beat_id": "rear_pegs",
            },
            "desk_beat": {
                "beat_id": "desk_beat",
                "axis_of_action": {"actor_a": "COLE", "actor_b": "$SPEAKERPHONE", "a_side": "east"},
            },
        }
        self.assertEqual(
            ds.resolve_beat_axis_partner_target("COLE", "workshop_excuse", beats, beat_order=["workshop_excuse", "rear_pegs"]),
            ("zone", "interrogator_seat_zone"),
        )
        self.assertEqual(
            ds.resolve_beat_axis_partner_target("COLE", "rear_pegs", beats, beat_order=["workshop_excuse", "rear_pegs"]),
            ("zone", "interrogator_seat_zone"),
        )
        self.assertEqual(
            ds.resolve_beat_axis_partner_target("COLE", "desk_beat", beats, beat_order=["desk_beat"]),
            ("prop", "SPEAKERPHONE"),
        )

    def test_shot_020_rise_and_walk_starts_north_and_ends_facing_east_across_table(self):
        # COLE sits at suspect_seat_zone (0.0, -0.765) facing North (0.0°), rises on west side,
        # walks to standing_over_table_zone (-1.20, 0.30), and aims across table toward interrogator_seat_zone (0.0, 0.765).
        side_xy = ds.resolve_chair_side_stand_xy(
            (0.0, -0.765), 0.0, (-1.20, 0.30), self.OBSTACLES, self.INTERROGATION_ROOM
        )
        path = ds.plan_walk_path(side_xy, (-1.20, 0.30), self.OBSTACLES, self.INTERROGATION_ROOM)
        dest_torso_yaw, _, _ = ds.compute_partner_aim_pose(
            (-1.20, 0.30), (0.0, 0.765), 180.0, posture="standing"
        )
        samples = ds.sample_walk_pose_track(
            path,
            start_frame=191,
            end_frame=200,
            start_yaw=0.0,
            dest_yaw=dest_torso_yaw,
            start_posture="standing",
            end_posture="standing",
        )
        by_frame = {f: (xy, yaw, frac) for f, xy, yaw, frac in samples}
        # Start frame (191): facing North (0.0°), NOT South (180.0°)
        start_diff = abs((by_frame[191][1] - 0.0 + 180.0) % 360.0 - 180.0)
        self.assertLess(start_diff, 1.0, f"expected North facing at start frame, got {by_frame[191][1]:.1f}°")
        # Mid frame (196): walking northward toward side of table (|yaw| < 20°)
        mid_diff = abs((by_frame[196][1] - 0.0 + 180.0) % 360.0 - 180.0)
        self.assertLess(mid_diff, 20.0, f"expected northward walk at mid frame, got {by_frame[196][1]:.1f}°")
        # End frame (200): torso angled East across table (-105° <= yaw <= -70°)
        end_yaw = (by_frame[200][1] + 180.0) % 360.0 - 180.0
        self.assertTrue(-105.0 <= end_yaw <= -70.0, f"expected eastward facing across table, got {end_yaw:.1f}°")


if __name__ == "__main__":
    unittest.main()
