# Unit tests for src/woodsites/acquisition/tile_plan.py.
#
# Run all tests from the repository folder:
#     python -m pytest                    (OSGeo4W Shell on Windows)
# The last line must say "passed" and nothing "failed".
#
# All polygons here are invented and lie around chip column 10, chip row 20.
# The numbers the expected results were worked out from, by hand:
#
#   chip column  9 covers 5529.6 - 6348.8 m east      tile columns 13-15
#   chip column 10 covers 6144.0 - 6963.2 m east      tile columns 15-17
#   chip column 11 covers 6758.4 - 7577.6 m east      tile columns 16-18
#   chip row    20 covers 12288.0 - 13107.2 m north   tile rows    30-32
#   chip row    21 covers 12902.4 - 13721.6 m north   tile rows    32-34
#
# Neighbouring chips overlap. Only chip column 10 covers 6348.8 - 6758.4 m,
# only chip column 11 covers 6963.2 - 7372.8 m, only chip row 20 covers
# 12492.8 - 12902.4 m and only chip row 21 covers 13107.2 - 13516.8 m.

import unittest

from osgeo import ogr

from woodsites.acquisition import grid
from woodsites.acquisition import tile_plan
from woodsites.acquisition.shared_types import Polygon, StateMismatch, Tile


def square(minx, miny):
    """An invented polygon shape: a square of 100 m with this lower-left corner."""
    return tile_plan.box_shape(minx, miny, minx + 100.0, miny + 100.0)


def polygon(site_id, land, shape):
    """An invented polygon as a polygon source would deliver it."""
    return Polygon(new_id=site_id + "_L01", site_id=site_id, land=land, shape=shape)


# Shapes that lie where only one chip covers them.
IN_CHIP_10_20 = square(6400.0, 12600.0)
IN_CHIP_11_20 = square(7000.0, 12600.0)
IN_CHIP_10_21 = square(6400.0, 13200.0)

# A shape that reaches from chip column 10 into chip column 11.
ACROSS_BORDER = tile_plan.box_shape(6700.0, 12600.0, 7000.0, 12700.0)


class TestBoxShape(unittest.TestCase):
    """box_shape: a rectangle as a GDAL shape."""

    def test_size_and_place(self):
        """The shape has the size and the place of the rectangle."""
        box = tile_plan.box_shape(1000.0, 2000.0, 1100.0, 2300.0)
        self.assertEqual(box.GetArea(), 30000.0)
        # GDAL gives the surrounding rectangle as (minx, maxx, miny, maxy).
        self.assertEqual(box.GetEnvelope(), (1000.0, 1100.0, 2000.0, 2300.0))


class TestChipsTouching(unittest.TestCase):
    """chips_touching: which chips touch one polygon."""

    def test_polygon_inside_one_chip(self):
        """A polygon where only one chip lies touches exactly that chip."""
        self.assertEqual(tile_plan.chips_touching(IN_CHIP_10_20), [(10, 20)])

    def test_polygon_across_a_chip_border(self):
        """A polygon reaching into the next chip column touches both chips."""
        self.assertEqual(tile_plan.chips_touching(ACROSS_BORDER), [(10, 20), (11, 20)])

    def test_sharing_only_an_edge_counts(self):
        """A polygon that starts exactly where chip column 10 ends still touches it."""
        on_the_edge = tile_plan.box_shape(6963.2, 12600.0, 7000.0, 12700.0)
        self.assertEqual(tile_plan.chips_touching(on_the_edge), [(10, 20), (11, 20)])

    def test_real_shape_decides_not_the_rectangle(self):
        """A triangle whose surrounding rectangle reaches chip (11, 21) but which itself does not."""
        triangle = ogr.CreateGeometryFromWkt("POLYGON((6700 12850,6800 12850,6700 12950,6700 12850))")
        # the rectangle around the triangle touches four chips ...
        self.assertEqual(grid.chips_near_box(6700.0, 12850.0, 6800.0, 12950.0),
                         [(10, 20), (10, 21), (11, 20), (11, 21)])
        # ... the triangle itself only three: its slanted side stays below the
        # corner where chip (11, 21) begins (6758.4 / 12902.4).
        self.assertEqual(tile_plan.chips_touching(triangle), [(10, 20), (10, 21), (11, 20)])


class TestChipsOfPolygons(unittest.TestCase):
    """chips_of_polygons: the chips of several polygons with their sites and states."""

    def test_sites_and_states_are_collected(self):
        """Every chip knows all sites and all states of the polygons that touch it."""
        polygons = [
            polygon("S9001", "Hessen", IN_CHIP_10_20),
            polygon("S9002", "Bayern", IN_CHIP_11_20),
            polygon("S9003", "Hessen", ACROSS_BORDER),
        ]
        chips = tile_plan.chips_of_polygons(polygons)
        self.assertEqual(sorted(chips), [(10, 20), (11, 20)])
        self.assertEqual(chips[(10, 20)], {"site_ids": {"S9001", "S9003"}, "lands": {"Hessen"}})
        self.assertEqual(chips[(11, 20)], {"site_ids": {"S9002", "S9003"}, "lands": {"Bayern", "Hessen"}})


class TestMajorityLand(unittest.TestCase):
    """majority_land: the rule which federal state a tile belongs to."""

    def test_most_chips_win(self):
        """The state with the most chips is chosen."""
        self.assertEqual(tile_plan.majority_land({"Hessen": 3, "Bayern": 1}), "Hessen")
        self.assertEqual(tile_plan.majority_land({"Hessen": 1, "Bayern": 2, "Thüringen": 1}), "Bayern")

    def test_tie_goes_to_first_in_alphabet(self):
        """On a tie the state that comes first in the alphabet is chosen, every time."""
        self.assertEqual(tile_plan.majority_land({"Hessen": 2, "Bayern": 2}), "Bayern")
        self.assertEqual(tile_plan.majority_land({"Sachsen-Anhalt": 1, "Sachsen": 1}), "Sachsen")

    def test_one_state(self):
        """With one state there is nothing to choose."""
        self.assertEqual(tile_plan.majority_land({"Saarland": 4}), "Saarland")

    def test_no_state_stops(self):
        """Without any state the function stops with an error."""
        with self.assertRaises(ValueError):
            tile_plan.majority_land({})


class TestPlanTiles(unittest.TestCase):
    """plan_tiles: from polygons to the tile plan."""

    def test_one_polygon_gives_nine_tiles(self):
        """One polygon in one chip needs the 3 x 3 tiles under that chip."""
        plan = tile_plan.plan_tiles([polygon("S9001", "Hessen", IN_CHIP_10_20)])
        by_hand = [
            "f01_E0006000_N0012000", "f01_E0006000_N0012400", "f01_E0006000_N0012800",
            "f01_E0006400_N0012000", "f01_E0006400_N0012400", "f01_E0006400_N0012800",
            "f01_E0006800_N0012000", "f01_E0006800_N0012400", "f01_E0006800_N0012800",
        ]
        self.assertEqual(list(plan), by_hand)
        self.assertEqual(plan["f01_E0006000_N0012000"],
                         Tile(a=15, b=30, land="Hessen", site_ids=("S9001",)))

    def test_across_border_gives_twelve_tiles(self):
        """A polygon in two chip columns needs tile columns 15-18, rows 30-32."""
        plan = tile_plan.plan_tiles([polygon("S9001", "Hessen", ACROSS_BORDER)])
        positions = []
        for tile_id in plan:
            positions.append((plan[tile_id].a, plan[tile_id].b))
        by_hand = []
        for a in (15, 16, 17, 18):
            for b in (30, 31, 32):
                by_hand.append((a, b))
        self.assertEqual(positions, by_hand)

    def test_two_states_share_tiles(self):
        """Tiles under chips of two states go to the majority; a tie goes to the first in the alphabet."""
        plan = tile_plan.plan_tiles([
            polygon("S9001", "Hessen", IN_CHIP_10_20),
            polygon("S9002", "Bayern", IN_CHIP_11_20),
            polygon("S9001", "Hessen", IN_CHIP_10_21),
        ])
        self.assertEqual(len(plan), 18)
        # only under the Hessen chip (10, 20):
        self.assertEqual(plan["f01_E0006000_N0012000"].land, "Hessen")
        self.assertEqual(plan["f01_E0006000_N0012000"].site_ids, ("S9001",))
        # under one Hessen chip and one Bayern chip: a tie
        self.assertEqual(plan["f01_E0006400_N0012000"].land, "Bayern")
        self.assertEqual(plan["f01_E0006400_N0012000"].site_ids, ("S9001", "S9002"))
        # under two Hessen chips and one Bayern chip: the majority
        self.assertEqual(plan["f01_E0006400_N0012800"].land, "Hessen")
        self.assertEqual(plan["f01_E0006400_N0012800"].site_ids, ("S9001", "S9002"))
        # only under the Bayern chip (11, 20):
        self.assertEqual(plan["f01_E0007200_N0012000"].land, "Bayern")
        self.assertEqual(plan["f01_E0007200_N0012000"].site_ids, ("S9002",))
        # only under the Hessen chip (10, 21):
        self.assertEqual(plan["f01_E0006000_N0013600"].land, "Hessen")

    def test_key_is_the_tile_id(self):
        """Every key of the plan is the id of the tile stored under it."""
        plan = tile_plan.plan_tiles([polygon("S9001", "Hessen", ACROSS_BORDER)])
        for tile_id, tile in plan.items():
            self.assertEqual(tile_id, tile.tile_id)

    def test_polygon_without_site(self):
        """A polygon without a site (other sources) brings its tiles and state, but no site."""
        no_site = Polygon(new_id="X1", land="Hessen", shape=IN_CHIP_10_20)
        plan = tile_plan.plan_tiles([no_site])
        self.assertEqual(len(plan), 9)
        self.assertEqual(plan["f01_E0006000_N0012000"], Tile(a=15, b=30, land="Hessen", site_ids=()))

    def test_no_polygons_gives_empty_plan(self):
        """Without polygons there is nothing to fetch."""
        self.assertEqual(tile_plan.plan_tiles([]), {})


# --- comparing a plan with the stored tiles (plain pytest functions) -------------
# An invented plan of three tiles and an invented store: one tile stored with the
# same state, one stored with another state, one not stored; and one stored tile
# that is not planned.

def invented_plan():
    """Three planned tiles, in plan order."""
    tiles = [Tile(a=15, b=30, land="Hessen", site_ids=("S9001",)),
             Tile(a=16, b=30, land="Hessen", site_ids=("S9001",)),
             Tile(a=17, b=30, land="Bayern", site_ids=("S9002",))]
    return {tile.tile_id: tile for tile in tiles}


def invented_store():
    return {grid.tile_id(15, 30): "Hessen",      # stored as planned
            grid.tile_id(17, 30): "Thüringen",   # stored, but planned for Bayern now
            grid.tile_id(99, 99): "Hessen"}      # stored, no longer planned


def test_tiles_to_fetch_are_the_planned_tiles_not_stored():
    assert tile_plan.tiles_to_fetch(invented_plan(), invented_store()) == [grid.tile_id(16, 30)]


def test_a_tile_with_another_state_is_not_fetched_again():
    """Stored is stored, whatever the state: it is listed, not fetched."""
    plan, stored = invented_plan(), invented_store()
    assert grid.tile_id(17, 30) not in tile_plan.tiles_to_fetch(plan, stored)
    assert tile_plan.state_mismatches(plan, stored) == [
        StateMismatch(tile_id=grid.tile_id(17, 30), planned="Bayern", stored="Thüringen")]


def test_stored_tiles_no_longer_planned():
    assert tile_plan.stored_not_planned(invented_plan(), invented_store()) == [grid.tile_id(99, 99)]


def test_empty_store_means_fetch_everything():
    plan = invented_plan()
    assert tile_plan.tiles_to_fetch(plan, {}) == list(plan)
    assert tile_plan.state_mismatches(plan, {}) == []
    assert tile_plan.stored_not_planned(plan, {}) == []


def test_summarise_plan():
    """All counts of a run, worked out by one function (the coordinator only calls it)."""
    shape = ogr.CreateGeometryFromWkt("POLYGON((0 0,1 0,1 1,0 0))")
    polygons = [Polygon(new_id="S9001_L01", site_id="S9001", land="Hessen", shape=shape),
                Polygon(new_id="S9001_L02", site_id="S9001", land="Hessen", shape=shape),
                Polygon(new_id="S9002_L01", site_id="S9002", land="Bayern", shape=shape),
                Polygon(new_id="X1", site_id="", land="Bayern", shape=shape)]
    report = tile_plan.summarise_plan(polygons, invented_plan(), invented_store())
    assert (report.polygons, report.sites, report.planned) == (4, 2, 3)
    assert report.planned_per_state == {"Bayern": 1, "Hessen": 2}
    assert report.stored_total == 3
    assert report.already_stored == 2
    assert report.to_fetch == (grid.tile_id(16, 30),)
    assert report.to_fetch_per_state == {"Bayern": 0, "Hessen": 1}
    assert report.state_mismatches == (
        StateMismatch(tile_id=grid.tile_id(17, 30), planned="Bayern", stored="Thüringen"),)
    assert report.stored_not_planned == (grid.tile_id(99, 99),)


def test_tiles_for_this_run_sorted_by_state_and_id():
    plan = invented_plan()
    tiles = tile_plan.tiles_for_this_run(plan, tuple(plan), only=None)
    assert [(t.land, t.tile_id) for t in tiles] == sorted((t.land, t.tile_id) for t in plan.values())
    assert tiles[0].land == "Bayern"


def test_tiles_for_this_run_only_one_state():
    plan = invented_plan()
    tiles = tile_plan.tiles_for_this_run(plan, tuple(plan), only="Hessen")
    assert [t.tile_id for t in tiles] == [grid.tile_id(15, 30), grid.tile_id(16, 30)]


def test_tiles_for_this_run_only_what_is_to_fetch():
    plan = invented_plan()
    tiles = tile_plan.tiles_for_this_run(plan, (grid.tile_id(16, 30),), only=None)
    assert [t.tile_id for t in tiles] == [grid.tile_id(16, 30)]
