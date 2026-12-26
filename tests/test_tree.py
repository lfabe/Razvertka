"""V04. Mimic the independent API7 views of a cone without importing pywin32."""
import unittest
from unittest.mock import Mock, patch

from probes.v24 import worker
from razvertka.kompas_v24 import tree
from tests.test_record import sample


class Object:
    def __init__(self, api, kind, **props):
        self.__dict__.update(api=api, Reference=len(api.all) + 1, ModelObjectType=kind,
                             Valid=True, Excluded=kind == 540, IsRollBacked=False,
                             parents=[], children=[], nested=[], Owner=self, Name="Узел",
                             ObjectError=0, **props)
        api.all.append(self)

    def __setattr__(self, name, value):
        self.api.writes.append((name, value))
        object.__setattr__(self, name, value)

    def SubFeatures(self, mode, through, library):
        assert through and library
        return tuple(self.nested)

    def Parents(self, mode):
        return tuple(self.parents)

    def Childrens(self, mode):
        return tuple(self.children)

    def Objects(self, kind):
        assert kind == 0
        return tuple(self.api.objects)

    def DefaultObject(self, kind):
        return self.api.system[kind]

    def Update(self):
        self.api.writes.append("Update")


class Cone:
    def __init__(self, flat=False):
        self.writes = []
        self.all = []
        self.record = sample()
        self.part = p = Object(self, 104)
        p.TopPart = p
        p.SheetMetalBendUnfoldParameters = Object(self, 0, Unfold=flat, IsCreated=True)
        self.system = {i: Object(self, i) for i in (1, 2, 3, 4, 71, 72, 73)}
        self.roles = dict(zip(self.record.features,
                              [Object(self, k) for k in (5, 545, 536, 5, 78, 537)]))
        a, shell, unbend, trim, cut, rebend = self.roles.values()
        shell.Sketch, cut.Sketch = a, trim
        cut.Body = Object(self, 115)
        shell.ResultBodies = p.ResultBodies = cut.Body
        origin = self.system[4]
        origin.nested.extend(o for o in self.system.values() if o != origin)
        origin.children.extend(origin.nested)
        p.nested.extend([origin, *self.roles.values()])
        shell.nested.extend(Object(self, 540) for _ in range(4))
        self.objects = [*self.system.values(), *self.roles.values(), *shell.nested]
        for obj, parents in [(a, [origin, self.system[1]]), (shell, [a]), (unbend, [shell]),
                             (trim, [origin, shell]), (cut, [trim]), (rebend, [shell])]:
            obj.parents.extend(parents)
        if flat:
            unfold = Object(self, 538)
            self.objects.append(unfold)
            p.nested.append(unfold)
            unfold.parents.append(shell)
        for bend in shell.nested:
            bend.parents.append(shell)
        for obj in self.objects:
            obj.Part = p
            for parent in obj.parents:
                parent.children.append(obj)
        for sketch, count in [(a, 4), (trim, 6)]:
            for kind in [7] * count + [8] * 12:
                edge = Object(self, kind, Part=p)
                edge.Owner = sketch
                self.objects.append(edge)
        self.writes.clear()

    def check(self):
        with patch.object(tree, "WindowsCom") as com, \
                patch.object(tree.storage, "read_record", return_value=self.record), \
                patch.object(tree.storage, "resolve_roles", return_value=self.roles):
            com.return_value.query.side_effect = lambda obj, interface: obj
            return tree.inspect_tree(self.part, self.record)


class TreeTests(unittest.TestCase):
    def test_upper_profile_repair_does_not_assume_which_end_is_smaller(self):
        for key,kind in (('upperPlane','плоскость'),('upperProfile','профиль')):
            self.assertIn(f'{kind} верхнего торца',str(tree.MissingRole(key)))

    def section_sample(self, key, bends):
        from dataclasses import replace
        api = Cone()
        part = api.part
        profile, shell = api.roles['profile'], api.roles['shell']
        api.record = replace(api.record,element=key,features=dict.fromkeys(tree.SECTION_TYPES))
        api.roles = dict(profile=profile,shell=shell)
        for item in (profile,shell,*api.system.values()):
            item.children[:] = [o for o in item.children
                                if o in (profile,shell,*api.system.values(),*shell.nested)]
        part.nested[:] = [api.system[4],profile,shell]
        api.objects = [*api.system.values(),profile,shell,*shell.nested]
        for _ in range(bends-4):
            bend = Object(api,540,Part=part)
            bend.parents.append(shell)
            shell.children.append(bend)
            shell.nested.append(bend)
            api.objects.append(bend)
        for prefix in ('base','top'):
            sketch = Object(api,5,Part=part)
            cut = Object(api,26,Part=part,Sketch=sketch,Cut=False,Direction=2)
            for node,parent in ((sketch,api.system[4]),(sketch,api.system[2]),(cut,sketch)):
                node.parents.append(parent)
                parent.children.append(node)
            api.roles[prefix+'Sketch'],api.roles[prefix+'Cut']=sketch,cut
            part.nested.extend([sketch,cut])
            api.objects.extend([sketch,cut])
        for role,n,m in (('profile',2*bends,5*bends),('baseSketch',4,8),('topSketch',4,8)):
            for kind in [7]*n+[8]*m:
                obj = Object(api,kind,Part=part)
                obj.Owner = api.roles[role]
                api.objects.append(obj)
        return api, shell

    def test_rectangular_profile_needs_six_bends_and_both_cuts(self):
        api,shell = self.section_sample('shaped.rect',6)
        self.assertEqual(api.check().foreign,())
        shell.nested.pop()
        api.writes.clear()
        self.reject(api,'UNVERIFIED_TREE')

    def test_flatoval_needs_two_ends_and_two_jog_arcs(self):
        api,shell = self.section_sample('shaped.flatoval',4)
        self.assertEqual(api.check().foreign,())
        shell.nested.pop()
        api.writes.clear()
        self.reject(api,'UNVERIFIED_TREE')
        api,_ = self.section_sample('shaped.flatoval',6)
        api.writes.clear()
        self.reject(api,'UNVERIFIED_TREE')

    def test_measured_polygon_counts_include_the_jog(self):
        for bends in (6,8,10,26,66):
            api,shell = self.section_sample('shaped.polygon',bends)
            self.assertEqual(api.check().foreign,())
            shell.nested.pop()
            api.writes.clear()
            self.reject(api,'UNVERIFIED_TREE')
        for bends in (4,5,7,68):
            api,_ = self.section_sample('shaped.polygon',bends)
            api.writes.clear()
            self.reject(api,'UNVERIFIED_TREE')

    def loft_sample(self,element,bend_count,edge_count,vertex_count):
        from dataclasses import replace
        api = Cone()
        p = api.part
        plane = Object(api,14,Part=p)
        upper = Object(api,5,Part=p)
        shell = api.roles["shell"]
        shell.ModelObjectType = 606
        shell.Sketch2 = upper
        bends = [Object(api,540,Part=p) for _ in range(bend_count-4)]
        shell.nested.extend(bends)
        api.roles.update(upperPlane=plane,upperProfile=upper)
        api.record = replace(api.record,element=element,features=dict.fromkeys(tree.ECCENTRIC_TYPES))
        p.nested[2:2] = [plane,upper]
        api.objects.extend([plane,upper,*bends])
        for node, parent in [(plane,api.system[1]),(upper,api.system[4]),(upper,plane),
                             (shell,upper),*((bend,shell) for bend in bends)]:
            node.parents.append(parent)
            parent.children.append(node)
        for role,count,vertices in [("profile",edge_count-4,vertex_count-12),
                                      ("upperProfile",edge_count,vertex_count),("trimSketch",45,90)]:
            for kind in [7]*count+[8]*vertices:
                edge = Object(api,kind,Part=p)
                edge.Owner = api.roles[role]
                api.objects.append(edge)
        return api,shell

    def test_transition_counts_and_missing_corner(self):
        api,shell = self.loft_sample('transition.01',17,21,59)
        self.assertEqual(api.check().foreign,())
        shell.nested.pop()
        api.writes.clear()
        self.reject(api,'UNVERIFIED_TREE')
        api,_ = self.loft_sample('transition.01',5,5,15)
        api.writes.clear()
        self.reject(api,'UNVERIFIED_TREE')

    def test_eccentric_profiles_and_five_bends(self):
        api,shell = self.loft_sample('cone.05',5,5,15)
        self.assertEqual(api.check().foreign,())
        shell.Sketch2 = api.roles["profile"]
        api.writes.clear()
        self.reject(api,"UNVERIFIED_TREE")
        shell.Sketch2 = api.roles["upperProfile"]
        shell.nested.pop()
        api.writes.clear()
        self.reject(api,"UNVERIFIED_TREE")

    def test_untrimmed_shell_does_not_own_a_users_cut(self):
        from dataclasses import replace
        api = Cone()
        api.record = replace(api.record, element="cylinder.01",
                             features={k: api.record.features[k] for k in ("profile", "shell")})
        api.roles = {k: api.roles[k] for k in api.record.features}
        snapshot = api.check()
        self.assertEqual(set(snapshot.roles), {"profile", "shell"})
        self.assertCountEqual([obj.kind for obj in snapshot.foreign], [536, 5, 78, 537])
        self.assertEqual(api.writes, [])

    def reject(self, api, code):
        with self.assertRaises(tree.GuardError) as caught:
            api.check()
        self.assertEqual(caught.exception.code, code)
        self.assertTrue(caught.exception.reason)
        self.assertEqual(api.writes, [])

    def test_section_contour_must_match_the_cone_type(self):
        from dataclasses import replace
        for element, sides in (("cone.03", 4), ("cone.04", 5)):
            api = Cone()
            plane = Object(api, 15, Part=api.part)
            sketch = Object(api, 5, Part=api.part)
            cut = Object(api, 26, Part=api.part, Sketch=sketch, Cut=False, Direction=2)
            api.roles.update(sectionPlane=plane, sectionSketch=sketch, sectionCut=cut)
            api.record = replace(api.record, element=element,
                                 features={k: str(v.Reference) for k,v in api.roles.items()})
            for obj, parents in ((plane, [api.system[2], api.system[73]]),
                                 (sketch, [api.system[4], plane]), (cut, [sketch])):
                api.part.nested.append(obj)
                api.objects.append(obj)
                obj.parents.extend(parents)
                for parent in parents:
                    parent.children.append(obj)
            for kind in [7, 8, 8]*sides:
                item = Object(api, kind, Part=api.part)
                item.Owner = sketch
                api.objects.append(item)
            api.writes.clear()
            self.assertEqual(api.check().roles, api.roles)
            other = "cone.03" if sides == 5 else "cone.04"
            api.record = replace(api.record, element=other)
            self.reject(api, "UNVERIFIED_TREE")

    def test_clean_tree(self):
        for flat in (False, True):
            api = Cone(flat)
            snap = api.check()
            self.assertEqual(snap.roles, api.roles)
            self.assertEqual(snap.unfolded, flat)
            self.assertEqual(snap.types["shell"], 545)
            self.assertIn("profile", snap.parents["shell"])
            self.assertFalse(any(snap.excluded.values()))
            self.assertEqual(api.writes, [])

    def test_keep_foreign_before_writes(self):
        for kind, location, suppressed in [(77, "root", False), (26, "container", False),
                                           (78, "nested", False), (5, "nested", True),
                                           (77, "child", True), (14, "container", True)]:
            with self.subTest(kind=kind, location=location):
                api = Cone(flat=True)
                obj = Object(api, kind, Part=api.part)
                obj.Excluded = suppressed
                shell = api.roles["shell"]
                {"container": api.objects, "nested": shell.nested, "root": api.part.nested,
                 "child": shell.children}[location].append(obj)
                api.writes.clear()
                snap = api.check()
                self.assertEqual([(x.kind, x.excluded) for x in snap.foreign], [(kind, suppressed)])
                self.assertEqual(snap.issues, ())
                self.assertEqual(api.writes, [])

    def test_keep_native_errors_after_rebuild(self):
        api = Cone()
        cut = Object(api, 26, Part=api.part)
        cut.ObjectError = 32
        plane = Object(api, 14, Part=api.part)
        plane.Valid, plane.ObjectError = False, 11
        api.part.Valid = False
        api.objects.extend([cut, plane])
        api.part.nested.extend([cut, plane])
        cut.children.append(plane)
        api.writes.clear()
        snap = api.check()
        self.assertEqual({i.error for i in snap.issues}, {11, 32})
        self.assertEqual(api.writes, [])

    def test_foreign_dependency_does_not_change_ownership(self):
        api = Cone()
        extra = Object(api, 70, Part=api.part)
        api.roles["shell"].children.append(extra)
        extra.parents.append(api.roles["shell"])
        self.assertEqual(api.check().foreign[0].reference, extra.Reference)
        self.assertEqual(api.writes, [])

    def test_native_errors_of_active_sheet_nodes(self):
        api = Cone(flat=True)
        unfold = api.part.nested[-1]
        unfold.Valid, unfold.ObjectError = False, 11
        bends = api.roles["shell"].nested
        bends[0].Excluded, bends[0].ObjectError = False, 32
        bends[1].ObjectError = 5
        api.writes.clear()
        snap = api.check()
        self.assertEqual(snap.foreign, ())
        self.assertEqual({(x.kind, x.error) for x in snap.issues}, {(538, 11), (540, 32)})
        self.assertEqual(api.writes, [])

    def test_unverified(self):
        for problem in ("role", "type", "unknown", "missing", "suppressed", "owner", "invalid"):
            with self.subTest(problem=problem):
                api = Cone()
                if problem == "role":
                    api.roles["profile"] = api.roles["trimSketch"]
                elif problem == "type":
                    api.roles["cut"].ModelObjectType = 26
                elif problem == "unknown":
                    api.objects.append(Object(api, 0, Part=api.part))
                elif problem == "missing":
                    api.roles["cut"].parents.clear()
                elif problem == "owner":
                    api.objects[-1].Owner = api.system[1]
                elif problem == "invalid":
                    api.roles["profile"].Valid = False
                else:
                    api.roles["shell"].Excluded = True
                api.writes.clear()
                self.reject(api, "MISSING_ROLE" if problem == "type" else "UNVERIFIED_TREE")

    def test_rebuild_retains_dimensions_and_highlights_error(self):
        api = Cone()
        extra = Object(api, 14, Part=api.part)
        extra.Valid, extra.ObjectError = False, 11
        api.objects.append(extra)
        snapshot = api.check()
        session = Mock(document=api.part, assert_current=Mock())
        native = Mock()
        native.RebuildDocument.return_value = True
        with patch.object(tree, "WindowsCom") as com, \
                patch.object(tree, "inspect_tree", return_value=snapshot):
            com.return_value.query.return_value = native
            result = tree.rebuild_and_inspect(session, api.record)
        self.assertIs(result, snapshot)
        native.RebuildDocument.assert_called_once()
        native.SelectionManager.Select.assert_called_once_with(extra)
        native.Undo.assert_not_called()
        native.Save.assert_not_called()

    def test_repair_requires_confirmation_and_same_selection(self):
        api = Cone()
        session = Mock(document=api.part, assert_current=Mock())
        record = api.record
        obj = api.roles["cut"]
        with patch.object(tree, "WindowsCom") as com, \
                patch.object(tree.storage, "read_record", return_value=record), \
                patch.object(tree.storage, "resolve_roles", return_value=api.roles), \
                patch.object(tree.storage, "feature_ids", return_value={"cut": "new-link"}), \
                patch("razvertka.kompas_v24.update.repair_record") as write:
            com.return_value.query.side_effect = lambda o, i: o
            api.part.SelectionManager = Mock(SelectedObjects=obj)
            prompt = Mock(return_value=False)
            self.assertIsNone(tree.repair_link(session, record, "cut", prompt))
            write.assert_not_called()
            api.part.SelectionManager.SelectedObjects = api.roles["profile"]
            with self.assertRaises(tree.GuardError):
                tree.repair_link(session, record, "cut", lambda text: True)
            write.assert_not_called()
            api.part.SelectionManager.SelectedObjects = obj
            def switch(text):
                api.part.SelectionManager.SelectedObjects = api.roles["trimSketch"]
                return True
            with self.assertRaises(tree.GuardError):
                tree.repair_link(session, record, "cut", switch)
            write.assert_not_called()
            api.part.SelectionManager.SelectedObjects = obj
            updated = tree.repair_link(session, record, "cut", lambda text: True)
            self.assertEqual(updated.features["cut"], "new-link")
            self.assertEqual(updated.revision, 2)
            write.assert_called_once_with(session, record, updated)

    def test_worker_offers_manual_recovery_without_auto_binding(self):
        api = Cone()
        session = Mock(document=api.part, assert_current=Mock())
        report, ask = Mock(), Mock(return_value=False)
        with patch.object(tree, "inspect_tree", side_effect=tree.MissingRole("cut")), \
                patch.object(tree, "repair_link") as repair:
            worker.inspect_edit(session, api.record, report, Mock(), ask)
        self.assertIn("вырез нахлёста", ask.call_args.args[0])
        repair.assert_not_called()
        report.assert_called_with("CANCELLED")
        self.assertEqual(api.writes, [])

    def test_worker_reports_nonfatal_error_even_when_feature_is_valid(self):
        api = Cone()
        hole = Object(api, 77, Part=api.part)
        hole.ObjectError = 32
        api.objects.append(hole)
        snapshot = api.check()
        session = Mock(document=api.part, assert_current=Mock())
        report, display = Mock(), Mock()
        with patch.object(tree, "inspect_tree", return_value=snapshot), \
                patch.object(tree, "highlight_issues") as highlight:
            worker.inspect_edit(session, api.record, report, display, None)
        highlight.assert_called_once_with(api.part, snapshot)
        report.assert_called_with("FEATURE_ERRORS", 1)
        self.assertIn("не пересекаются", display.call_args.args[0])

    def test_changed_dimension_same_graph(self):
        api = Cone()
        api.roles["profile"].Name = "Другое имя"
        api.roles["profile"].Radius = 160
        api.writes.clear()
        self.assertEqual(api.check().roles["profile"].Radius, 160)
        self.assertEqual(api.writes, [])
