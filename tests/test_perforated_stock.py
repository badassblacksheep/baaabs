"""Physical dimensions, stock placement and closed cut solids of the active skin."""
import json
from pathlib import Path
import sys
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'tools'))

import perforated_stock as stock


def rectangle(x0, y0, x1, y1):
    return np.array([[x0,y0],[x1,y0],[x1,y1],[x0,y1]],dtype=float)


def area3(points):
    shifted = np.asarray(points)-points[0]
    return np.linalg.norm(np.cross(shifted, np.roll(shifted,-1,axis=0)).sum(axis=0))/2


class PerforatedStockTests(unittest.TestCase):
    def setUp(self):
        self.s = stock.stock_dimensions()

    def solid_front_area(self, outline, holes=()):
        xyz, tri = stock.cut_mesh(outline,holes)
        coords = xyz[tri].astype(float)
        normal = np.cross(coords[:,1]-coords[:,0],coords[:,2]-coords[:,0])
        np.testing.assert_allclose(np.unique(xyz[:,2]),[-self.s.thickness,0],rtol=1e-6)
        top = np.all(coords[:,:,2]==0,axis=1)
        self.assertTrue(np.all(normal[top,2]>0))
        # Each edge has exactly two uses, in opposite directions.
        forward = np.concatenate((tri[:,[0,1]],tri[:,[1,2]],tri[:,[2,0]]))
        def keys(edges):
            return np.sort(edges[:,0].astype(np.int64)*len(xyz)+edges[:,1])
        actual = keys(forward)
        np.testing.assert_array_equal(actual,keys(forward[:,::-1]))
        self.assertEqual(len(actual),len(np.unique(actual)))
        return normal[top,2].sum()/2

    def test_single_punch_and_partially_sheared_punch(self):
        s = self.s
        np.testing.assert_allclose([s.length,s.width,s.radius*2,s.pitch,s.thickness],
                                   np.array([120,48,.5,11/16,.0359])*stock.INCH)
        y = s.first_row+4*s.row_step
        x = 8*s.pitch
        full = rectangle(x-s.pitch/2,y-s.row_step/2,x+s.pitch/2,y+s.row_step/2)
        half = rectangle(x,y-s.row_step/2,x+s.pitch/2,y+s.row_step/2)
        count = stock.CIRCLE_SEGMENTS
        punch_area = count*s.radius**2*np.sin(2*np.pi/count)/2
        expected = s.pitch*s.row_step-punch_area
        self.assertAlmostEqual(self.solid_front_area(full),expected,delta=1e-9)
        self.assertAlmostEqual(self.solid_front_area(half),expected/2,delta=1e-9)
        # The physical stock end passes through the center of every even row.
        stock_end = half-np.array([x,0])
        self.assertAlmostEqual(self.solid_front_area(stock_end),expected/2,delta=1e-9)

    def test_service_cut_is_an_opening_in_both_faces_and_the_cut_edges(self):
        s = self.s
        outside = rectangle(1.5*s.pitch,s.first_row,8.6*s.pitch,s.first_row+5.7*s.row_step)
        opening = np.array([[2.72*s.pitch,2.13*s.row_step],[6.48*s.pitch,2.41*s.row_step],
                            [6.33*s.pitch,4.8*s.row_step],[3.01*s.pitch,4.9*s.row_step]])
        intact = self.solid_front_area(outside)
        removed = self.solid_front_area(opening)
        actual = self.solid_front_area(outside,[opening])
        self.assertAlmostEqual(actual,intact-removed,delta=1e-8)

    def test_grazing_panel_edges_survive_float32_export(self):
        panels = json.loads((ROOT/'site/assets/earl-panel-layout.json').read_text())['pieces']
        for panel in panels:
            if panel['id'] not in ('B-D-035','B-P-037'):
                continue
            cut = stock.place_panel(panel['vertices_m'],panel['holes_m'])
            _, (xyz,tri) = stock.instanced_cut(cut.outline,cut.holes)
            coords = xyz.astype(np.float32)[tri]
            normal = np.cross(coords[:,1]-coords[:,0],coords[:,2]-coords[:,0])
            self.assertFalse(np.any(np.all(normal==0,axis=1)))
            self.assertTrue(np.all(normal[np.all(coords[:,:,2]==0,axis=1),2]>0))
            self.assertTrue(np.all(normal[np.all(coords[:,:,2]<0,axis=1),2]<0))

    def test_oversize_blank_order_is_stable_at_a_half_turn(self):
        panel = next(p for p in json.loads((ROOT/'site/assets/earl-panel-layout.json').read_text())['pieces']
                     if p['id'] == 'B-D-031')
        xyz = np.array(panel['vertices_m'])
        original = stock.place_panel_cuts(xyz)
        rng = np.random.default_rng(42)
        for _ in range(12):
            cuts = stock.place_panel_cuts(xyz+rng.uniform(-8e-15, 8e-15, xyz.shape))
            for a, b in zip(original, cuts, strict=True):
                np.testing.assert_allclose([a.origin,a.u_axis,a.v_axis],
                                           [b.origin,b.u_axis,b.v_axis], rtol=0, atol=2e-7)

    def test_register_blanks_fit_and_preserve_each_installed_contour_and_opening(self):
        panels = json.loads((ROOT/'site/assets/earl-panel-layout.json').read_text())['pieces']
        count = aperture_count = 0
        for panel in panels:
            cuts = stock.place_panel_cuts(panel['vertices_m'],panel['holes_m'])
            world_holes = []
            area = 0.
            for cut in cuts:
                matrix = np.array([cut.u_axis,cut.v_axis,cut.normal])
                np.testing.assert_allclose(matrix@matrix.T,np.eye(3),atol=1e-12)
                self.assertAlmostEqual(np.linalg.det(matrix),1.)
                self.assertTrue(np.all(cut.outline.min(axis=0)>=-1e-10))
                self.assertTrue(np.all(cut.outline.max(axis=0)<=[self.s.length+1e-10,self.s.width+1e-10]))
                area += area3(cut.to_world(cut.outline))
                world_holes.extend(cut.to_world(h) for h in cut.holes)
            self.assertAlmostEqual(area,area3(panel['vertices_m']),places=7,msg=panel['id'])
            if len(cuts)==1:
                np.testing.assert_allclose(cuts[0].to_world(cuts[0].outline),panel['vertices_m'],atol=1e-6)
            self.assertEqual(len(world_holes),len(panel['holes_m']))
            for got,want in zip(world_holes,panel['holes_m']):
                np.testing.assert_allclose(got,want,atol=1e-6)
            count += len(cuts)
            aperture_count += len(world_holes)
        self.assertEqual((len(panels),count,aperture_count),(206,226,3))


if __name__ == '__main__':
    unittest.main()
