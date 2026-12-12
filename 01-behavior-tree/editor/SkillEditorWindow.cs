#if UNITY_EDITOR
// 技能编辑器窗口：可视化编辑 skills/*.json，保存为运行时可直接加载的 JSON。
// 只在 Unity 编辑器程序集编译；不进入玩家构建，不污染 runtime/ 的零依赖。
using System;
using System.Collections.Generic;
using System.IO;
using System.Text;
using DSH.BT;
using UnityEditor;
using UnityEngine;

namespace DSH.SkillEditor
{
    public sealed class SkillEditorWindow : EditorWindow
    {
        const float ListWidth = 250f;
        const float LabelWidth = 150f;

        string _skillsDir;
        List<string> _files = new List<string>();
        readonly Dictionary<string, string> _fileStatus = new Dictionary<string, string>();
        int _selectedIndex = -1;

        SkillEditorModel _model;
        List<SkillEditorIssue> _issues = new List<SkillEditorIssue>();
        HashSet<string> _errorPaths = new HashSet<string>();
        SkillRuntimeCheck _runtimeCheck;
        string _savedSnapshot = "";

        Vector2 _listScroll;
        Vector2 _detailScroll;
        bool _showExtraArgs;
        bool _showWarnings = true;
        GUIStyle _errorLabelStyle;
        GUIStyle _errorMarkStyle;

        [MenuItem("Tools/DSH/技能编辑器")]
        public static void Open()
        {
            var window = GetWindow<SkillEditorWindow>("技能编辑器");
            window.minSize = new Vector2(980f, 620f);
            window.Show();
        }

        void OnEnable()
        {
            _skillsDir = SkillEditorPaths.ResolveSkillsDir();
            RefreshFiles();
            if (_selectedIndex < 0 && _files.Count > 0) Select(0, force: true);
        }

        // ------------------------------------------------------------------
        // 文件列表 / 选择
        // ------------------------------------------------------------------

        void RefreshFiles()
        {
            var keepPath = _model != null ? _model.SourcePath : null;
            _files = SkillEditorPaths.ListSkillFiles(_skillsDir);
            _fileStatus.Clear();
            foreach (var file in _files)
            {
                try
                {
                    SkillDefinition def;
                    string error;
                    var ok = SkillEditorJson.TryLoadRuntime(File.ReadAllText(file, Encoding.UTF8), out def, out error);
                    _fileStatus[file] = ok ? "" : error;
                }
                catch (Exception ex)
                {
                    _fileStatus[file] = ex.Message;
                }
            }

            _selectedIndex = -1;
            if (!string.IsNullOrEmpty(keepPath))
            {
                for (var i = 0; i < _files.Count; i++)
                {
                    if (string.Equals(_files[i], keepPath, StringComparison.Ordinal))
                    {
                        _selectedIndex = i;
                        break;
                    }
                }
            }
        }

        void Select(int index, bool force = false)
        {
            if (index < 0 || index >= _files.Count)
            {
                _model = null;
                _selectedIndex = -1;
                return;
            }
            if (!force && _model != null && _model.Dirty)
            {
                if (!EditorUtility.DisplayDialog("有未保存修改",
                    "当前技能有未保存的修改，切换文件会丢失。继续？", "丢弃修改", "取消"))
                    return;
            }
            try
            {
                _model = SkillEditorJson.LoadFile(_files[index]);
                _selectedIndex = index;
                _savedSnapshot = SkillEditorJson.ToJson(_model);
                _issues = _model.Validate();
                UpdateErrorPaths();
                RunRuntimeCheck(quiet: true);
                _detailScroll = Vector2.zero;
            }
            catch (Exception ex)
            {
                _model = null;
                _selectedIndex = index;
                _runtimeCheck = SkillRuntimeCheck.Failure("读取失败：" + ex.Message);
                EditorUtility.DisplayDialog("读取技能失败", _files[index] + "\n\n" + ex.Message, "好");
            }
        }

        void SelectByPath(string path)
        {
            for (var i = 0; i < _files.Count; i++)
            {
                if (string.Equals(_files[i], path, StringComparison.Ordinal)) { Select(i, force: true); return; }
            }
        }

        // ------------------------------------------------------------------
        // 文件操作
        // ------------------------------------------------------------------

        void NewSkill()
        {
            if (_model != null && _model.Dirty &&
                !EditorUtility.DisplayDialog("有未保存修改", "新建技能会丢失当前修改。继续？", "继续", "取消"))
                return;

            var id = "new_skill";
            var n = 2;
            while (File.Exists(SkillEditorPaths.FilePathForId(_skillsDir, id))) id = "new_skill_" + (n++);

            _model = SkillEditorModel.CreateNew(id);
            _model.SourcePath = SkillEditorPaths.FilePathForId(_skillsDir, id);
            _savedSnapshot = "";
            _model.Dirty = true;
            _selectedIndex = -1;
            _issues.Clear();
            _errorPaths.Clear();
            _runtimeCheck = null;
            _detailScroll = Vector2.zero;
        }

        void DuplicateSkill()
        {
            if (_model == null)
            {
                EditorUtility.DisplayDialog("没有选中技能", "先在左侧选择一个要复制的技能。", "好");
                return;
            }
            var copy = _model.Clone();
            var id = string.IsNullOrEmpty(_model.Id) ? "copy" : _model.Id + "_copy";
            var n = 2;
            while (File.Exists(SkillEditorPaths.FilePathForId(_skillsDir, id))) id = copy.Id + "_copy" + (n++);
            copy.Id = id;
            copy.Name = string.IsNullOrEmpty(_model.Name) ? id : _model.Name + "（副本）";
            copy.SourcePath = SkillEditorPaths.FilePathForId(_skillsDir, id);
            copy.Dirty = true;
            _model = copy;
            _savedSnapshot = "";
            _selectedIndex = -1;
            _issues.Clear();
            _errorPaths.Clear();
            RunRuntimeCheck(quiet: true);
            _detailScroll = Vector2.zero;
        }

        void DeleteSkill()
        {
            if (_model == null || string.IsNullOrEmpty(_model.SourcePath))
            {
                EditorUtility.DisplayDialog("没有可删除的文件", "先选中一个已保存的技能。", "好");
                return;
            }
            var path = _model.SourcePath;
            if (!EditorUtility.DisplayDialog("删除技能", "确定删除 " + SkillEditorPaths.DisplayPath(path) + "？\n此操作不可撤销。", "删除", "取消"))
                return;
            try
            {
                SkillEditorJson.DeleteFile(path);
                AssetDatabase.Refresh();
                _model = null;
                _selectedIndex = -1;
                RefreshFiles();
                if (_files.Count > 0) Select(0, force: true);
            }
            catch (Exception ex)
            {
                EditorUtility.DisplayDialog("删除失败", ex.Message, "好");
            }
        }

        void SaveCurrent()
        {
            if (_model == null) return;

            List<SkillEditorIssue> errors;
            if (!SkillEditorJson.CanSave(_model, out errors))
            {
                _issues = _model.Validate();
                UpdateErrorPaths();
                var lines = new List<string>();
                for (var i = 0; i < errors.Count && i < 8; i++) lines.Add("• " + errors[i].Message);
                if (errors.Count > 8) lines.Add("… 共 " + errors.Count + " 条错误");
                EditorUtility.DisplayDialog("校验失败，未保存", string.Join("\n", lines.ToArray()), "去修改");
                return;
            }

            var newPath = SkillEditorPaths.FilePathForId(_skillsDir, _model.Id);
            var oldPath = _model.SourcePath;
            if (!string.IsNullOrEmpty(oldPath) && File.Exists(oldPath) &&
                !string.Equals(Path.GetFullPath(oldPath), Path.GetFullPath(newPath), StringComparison.Ordinal))
            {
                if (!EditorUtility.DisplayDialog("技能 ID 已修改",
                    "技能 ID 变成了「" + _model.Id + "」，文件将另存为 " + Path.GetFileName(newPath) +
                    " 并删除旧文件 " + Path.GetFileName(oldPath) + "。继续？", "另存并删除旧文件", "取消"))
                    return;
            }

            try
            {
                SkillEditorJson.SaveFile(newPath, _model);
                if (!string.IsNullOrEmpty(oldPath) && File.Exists(oldPath) &&
                    !string.Equals(Path.GetFullPath(oldPath), Path.GetFullPath(newPath), StringComparison.Ordinal))
                    SkillEditorJson.DeleteFile(oldPath);

                _model.SourcePath = newPath;
                _savedSnapshot = SkillEditorJson.ToJson(_model);
                _model.Dirty = false;
                AssetDatabase.Refresh();
                RefreshFiles();
                SelectByPath(newPath);
                _issues = _model.Validate();
                UpdateErrorPaths();
                RunRuntimeCheck(quiet: true);
                ShowNotification(new GUIContent("已保存 " + Path.GetFileName(newPath)));
            }
            catch (Exception ex)
            {
                EditorUtility.DisplayDialog("保存失败", ex.Message, "好");
            }
        }

        void ValidateCurrent()
        {
            if (_model == null) return;
            _issues = _model.Validate();
            UpdateErrorPaths();
            var errors = _issues.FindAll(x => x.IsError);
            if (errors.Count == 0)
                ShowNotification(new GUIContent("校验通过：可以保存（" + _issues.Count + " 条警告）"));
            else
                EditorUtility.DisplayDialog("校验失败", "共 " + errors.Count + " 条错误，已高亮相关字段。", "好");
        }

        void RunRuntimeCheck(bool quiet = false)
        {
            if (_model == null) return;
            _runtimeCheck = SkillEditorJson.CheckRuntime(_model);
            if (!quiet && !_runtimeCheck.Ok)
                EditorUtility.DisplayDialog("运行时一致性检查",
                    _runtimeCheck.Message + "\n\n" + string.Join("\n", _runtimeCheck.Diffs.ToArray()), "好");
        }

        void UpdateErrorPaths()
        {
            _errorPaths.Clear();
            foreach (var issue in _issues)
                if (issue.IsError && !string.IsNullOrEmpty(issue.Path))
                    _errorPaths.Add(issue.Path);
        }

        bool HasError(string path)
        {
            return _errorPaths.Contains(path);
        }

        bool HasErrorPrefix(string prefix)
        {
            foreach (var path in _errorPaths)
                if (path.StartsWith(prefix, StringComparison.Ordinal)) return true;
            return false;
        }

        // ------------------------------------------------------------------
        // OnGUI
        // ------------------------------------------------------------------

        void OnGUI()
        {
            EnsureStyles();
            DrawToolbar();
            EditorGUILayout.BeginHorizontal();
            DrawFileList();
            DrawDetail();
            EditorGUILayout.EndHorizontal();

            // 真实的 dirty 判定：当前序列化文本和上次保存文本不同。
            if (_model != null && !_model.Dirty)
            {
                try
                {
                    _model.Dirty = SkillEditorJson.ToJson(_model) != _savedSnapshot;
                }
                catch (Exception)
                {
                    _model.Dirty = true;
                }
            }
        }

        void EnsureStyles()
        {
            if (_errorLabelStyle != null) return;
            _errorLabelStyle = new GUIStyle(EditorStyles.label);
            _errorLabelStyle.normal.textColor = new Color(0.92f, 0.28f, 0.28f);
            _errorMarkStyle = new GUIStyle(EditorStyles.boldLabel);
            _errorMarkStyle.normal.textColor = new Color(0.92f, 0.28f, 0.28f);
            _errorMarkStyle.alignment = TextAnchor.MiddleCenter;
        }

        void DrawToolbar()
        {
            EditorGUILayout.BeginHorizontal(EditorStyles.toolbar);
            if (GUILayout.Button("刷新", EditorStyles.toolbarButton, GUILayout.Width(60))) RefreshFiles();
            if (GUILayout.Button("选择目录…", EditorStyles.toolbarButton, GUILayout.Width(90)))
            {
                var picked = EditorUtility.OpenFolderPanel("选择技能 JSON 目录", _skillsDir, "");
                if (!string.IsNullOrEmpty(picked))
                {
                    _skillsDir = SkillEditorPaths.ResolveSkillsDir(picked);
                    _model = null;
                    _selectedIndex = -1;
                    RefreshFiles();
                    if (_files.Count > 0) Select(0, force: true);
                }
            }
            GUILayout.Label("技能目录：" + _skillsDir, EditorStyles.miniLabel);
            GUILayout.FlexibleSpace();
            GUILayout.Label(UnityEngine.Application.unityVersion, EditorStyles.miniLabel);
            EditorGUILayout.EndHorizontal();
        }

        void DrawFileList()
        {
            EditorGUILayout.BeginVertical(GUILayout.Width(ListWidth));
            EditorGUILayout.LabelField("技能文件（" + _files.Count + "）", EditorStyles.boldLabel);

            if (!Directory.Exists(_skillsDir))
            {
                EditorGUILayout.HelpBox("技能目录不存在。\n保存或新建技能时会自动创建。", MessageType.Warning);
            }

            _listScroll = EditorGUILayout.BeginScrollView(_listScroll, GUILayout.ExpandHeight(true));
            for (var i = 0; i < _files.Count; i++)
            {
                var file = _files[i];
                var name = Path.GetFileNameWithoutExtension(file);
                var error = _fileStatus.ContainsKey(file) ? _fileStatus[file] : "";
                var label = (string.IsNullOrEmpty(error) ? "● " : "✗ ") + name;
                var style = new GUIStyle(GUI.skin.button) { alignment = TextAnchor.MiddleLeft };
                if (i == _selectedIndex) style.fontStyle = FontStyle.Bold;

                var previous = GUI.backgroundColor;
                if (i == _selectedIndex) GUI.backgroundColor = new Color(0.55f, 0.75f, 1f);
                else if (!string.IsNullOrEmpty(error)) GUI.backgroundColor = new Color(1f, 0.72f, 0.72f);
                if (GUILayout.Button(label, style, GUILayout.Height(23f))) Select(i);
                GUI.backgroundColor = previous;

                if (!string.IsNullOrEmpty(error))
                    EditorGUILayout.LabelField("   " + error, EditorStyles.miniLabel);
            }
            EditorGUILayout.EndScrollView();

            EditorGUILayout.Space();
            if (GUILayout.Button("新建技能")) NewSkill();
            EditorGUILayout.BeginHorizontal();
            if (GUILayout.Button("复制技能")) DuplicateSkill();
            if (GUILayout.Button("删除技能")) DeleteSkill();
            EditorGUILayout.EndHorizontal();
            EditorGUILayout.EndVertical();
        }

        void DrawDetail()
        {
            EditorGUILayout.BeginVertical();
            if (_model == null)
            {
                EditorGUILayout.HelpBox("从左侧选择一个技能 JSON，或点「新建技能」。\n\n" +
                    "编辑器保存的 JSON 与手写 JSON 完全等价（测试见 evidence/equivalence_test.log）。", MessageType.Info);
            }
            else
            {
                _detailScroll = EditorGUILayout.BeginScrollView(_detailScroll);
                DrawDetailContent();
                EditorGUILayout.EndScrollView();
            }
            EditorGUILayout.EndVertical();
        }

        void DrawDetailContent()
        {
            DrawHeader();
            EditorGUILayout.Space();
            DrawRuntimePanel();
            DrawIssuePanel();
            EditorGUILayout.Space();
            DrawSkillFields();
            EditorGUILayout.Space();
            DrawPhases();
        }

        void DrawHeader()
        {
            EditorGUILayout.BeginHorizontal();
            var fileLabel = string.IsNullOrEmpty(_model.SourcePath)
                ? "（未保存的新技能）"
                : SkillEditorPaths.DisplayPath(_model.SourcePath);
            EditorGUILayout.LabelField(fileLabel + (_model.Dirty ? "  *未保存*" : ""), EditorStyles.boldLabel);
            GUI.backgroundColor = new Color(0.6f, 0.9f, 0.6f);
            if (GUILayout.Button("保存", GUILayout.Width(70), GUILayout.Height(24))) SaveCurrent();
            GUI.backgroundColor = Color.white;
            if (GUILayout.Button("校验", GUILayout.Width(70), GUILayout.Height(24))) ValidateCurrent();
            if (GUILayout.Button("用运行时重新校验", GUILayout.Width(140), GUILayout.Height(24))) RunRuntimeCheck();
            EditorGUILayout.EndHorizontal();
        }

        void DrawRuntimePanel()
        {
            if (_runtimeCheck == null) return;
            var type = _runtimeCheck.Ok ? MessageType.Info : MessageType.Error;
            var text = _runtimeCheck.Message;
            if (_runtimeCheck.Diffs.Count > 0)
            {
                var lines = new List<string> { text };
                for (var i = 0; i < _runtimeCheck.Diffs.Count && i < 8; i++) lines.Add("• " + _runtimeCheck.Diffs[i]);
                if (_runtimeCheck.Diffs.Count > 8) lines.Add("… 共 " + _runtimeCheck.Diffs.Count + " 处");
                text = string.Join("\n", lines.ToArray());
            }
            EditorGUILayout.HelpBox(text, type);
        }

        void DrawIssuePanel()
        {
            if (_issues.Count == 0) return;
            var errors = _issues.FindAll(x => x.IsError);
            var warnings = _issues.FindAll(x => !x.IsError);
            if (errors.Count > 0)
            {
                var lines = new List<string> { "校验失败（" + errors.Count + " 条错误，保存被阻止）：" };
                for (var i = 0; i < errors.Count && i < 10; i++) lines.Add("• " + errors[i].Path + "：" + errors[i].Message);
                if (errors.Count > 10) lines.Add("…");
                EditorGUILayout.HelpBox(string.Join("\n", lines.ToArray()), MessageType.Error);
            }
            if (warnings.Count > 0 && _showWarnings)
            {
                _showWarnings = EditorGUILayout.Foldout(_showWarnings, "警告（" + warnings.Count + " 条，不阻止保存）");
                if (_showWarnings)
                {
                    var lines = new List<string>();
                    for (var i = 0; i < warnings.Count && i < 10; i++) lines.Add("• " + warnings[i].Path + "：" + warnings[i].Message);
                    if (lines.Count > 0) EditorGUILayout.HelpBox(string.Join("\n", lines.ToArray()), MessageType.Warning);
                }
            }
        }

        void DrawSkillFields()
        {
            EditorGUILayout.LabelField("技能属性", EditorStyles.boldLabel);
            _model.Id = LabeledTextField("id", "技能 ID", _model.Id);
            _model.Name = LabeledTextField("name", "技能名称", _model.Name);

            _model.HasCooldown = EditorGUILayout.ToggleLeft("启用冷却（cooldown）", _model.HasCooldown);
            if (_model.HasCooldown)
                _model.Cooldown = LabeledFloat("cooldown", "冷却（秒）", _model.Cooldown);

            _model.HasAnimClip = EditorGUILayout.ToggleLeft("绑定动画剪辑（animClip，剪辑 asset 名）", _model.HasAnimClip);
            if (_model.HasAnimClip)
                _model.AnimClip = LabeledTextField("animClip", "动画剪辑名", _model.AnimClip);

            _model.HasAnimEnd = EditorGUILayout.ToggleLeft("声明动画使用比例（animEnd，0~1）", _model.HasAnimEnd);
            if (_model.HasAnimEnd)
            {
                _model.AnimEnd = LabeledFloat("animEnd", "animEnd", _model.AnimEnd);
                EditorGUILayout.HelpBox("animEnd<1 时，收招切回 Idle 会延迟到动画进度 animEnd，例如 4.25s 剪辑用 0.4 → 1.70s 切回。",
                    MessageType.None);
            }

            _model.HasCancelableFrom = EditorGUILayout.ToggleLeft("配置可取消起点（cancelableFrom）", _model.HasCancelableFrom);
            if (_model.HasCancelableFrom)
            {
                _model.CancelableFrom = LabeledFloat("cancelableFrom", "可取消起点（秒）", _model.CancelableFrom);
                EditorGUILayout.LabelField("提示：小于 0 表示不可取消；保存前会提示是否超过技能总时长。", EditorStyles.miniLabel);
            }

            var total = _model.TotalDuration;
            EditorGUILayout.LabelField("技能总时长", total.ToString("0.###") + " s（= 各阶段 duration 之和）");
        }

        void DrawPhases()
        {
            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField("阶段列表（顺序执行，开始/结束时间自动计算）", EditorStyles.boldLabel);
            if (GUILayout.Button("+ 添加阶段", GUILayout.Width(90)))
            {
                _model.Phases.Add(new SkillEditorPhase { Name = "阶段" + (_model.Phases.Count + 1), Duration = 0.2 });
            }
            EditorGUILayout.EndHorizontal();

            var deletePhase = -1;
            for (var i = 0; i < _model.Phases.Count; i++)
                DrawPhase(i, ref deletePhase);
            if (deletePhase >= 0 && deletePhase < _model.Phases.Count)
                _model.Phases.RemoveAt(deletePhase);

            if (_model.Phases.Count == 0)
                EditorGUILayout.HelpBox("技能至少需要一个阶段，否则不能保存。", MessageType.Error);
        }

        void DrawPhase(int index, ref int deletePhase)
        {
            var phase = _model.Phases[index];
            var phasePath = "phases[" + index + "]";
            var hasError = HasErrorPrefix(phasePath);

            var previous = GUI.backgroundColor;
            if (hasError) GUI.backgroundColor = new Color(1f, 0.62f, 0.62f);
            EditorGUILayout.BeginVertical(EditorStyles.helpBox);
            GUI.backgroundColor = previous;

            double start, end;
            _model.PhaseWindow(index, out start, out end);

            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField("阶段 " + (index + 1), EditorStyles.boldLabel, GUILayout.Width(60f));
            EditorGUILayout.LabelField("开始 " + start.ToString("0.###") + "s", GUILayout.Width(90f));
            EditorGUILayout.LabelField("结束 " + end.ToString("0.###") + "s", GUILayout.Width(90f));
            GUILayout.FlexibleSpace();
            EditorGUI.BeginDisabledGroup(index == 0);
            if (GUILayout.Button("↑", GUILayout.Width(26f))) MovePhase(index, -1);
            EditorGUI.EndDisabledGroup();
            EditorGUI.BeginDisabledGroup(index == _model.Phases.Count - 1);
            if (GUILayout.Button("↓", GUILayout.Width(26f))) MovePhase(index, 1);
            EditorGUI.EndDisabledGroup();
            if (GUILayout.Button("删除阶段", GUILayout.Width(80f))) deletePhase = index;
            EditorGUILayout.EndHorizontal();

            phase.Name = LabeledTextField(phasePath + ".name", "阶段名称", phase.Name);
            phase.Duration = LabeledFloat(phasePath + ".duration", "时长（秒）", phase.Duration);

            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField("事件", EditorStyles.boldLabel, GUILayout.Width(LabelWidth));
            var addTypes = new List<string>(SkillEditorEvent.KnownTypes);
            addTypes.Add("custom");
            var addIndex = addTypes.IndexOf(GetAddType());
            if (addIndex < 0) addIndex = addTypes.Count - 1;
            var picked = EditorGUILayout.Popup(addIndex, addTypes.ToArray(), GUILayout.Width(110f));
            if (picked != addIndex) _addEventType = addTypes[picked];
            if (GUILayout.Button("+ 添加事件", GUILayout.Width(90f)))
                phase.Events.Add(SkillEditorEvent.Create(GetAddType()));
            EditorGUILayout.EndHorizontal();

            var deleteEvent = -1;
            for (var j = 0; j < phase.Events.Count; j++)
                DrawEvent(phase, j, phasePath + ".events[" + j + "]", ref deleteEvent);
            if (deleteEvent >= 0 && deleteEvent < phase.Events.Count)
                phase.Events.RemoveAt(deleteEvent);

            EditorGUILayout.EndVertical();
            EditorGUILayout.Space();
        }

        string _addEventType = "hitbox";

        string GetAddType()
        {
            return string.IsNullOrEmpty(_addEventType) ? "hitbox" : _addEventType;
        }

        void MovePhase(int index, int delta)
        {
            var target = index + delta;
            if (target < 0 || target >= _model.Phases.Count) return;
            var item = _model.Phases[index];
            _model.Phases.RemoveAt(index);
            _model.Phases.Insert(target, item);
        }

        void DrawEvent(SkillEditorPhase phase, int index, string evtPath, ref int deleteEvent)
        {
            var evt = phase.Events[index];
            var hasError = HasErrorPrefix(evtPath);
            var previous = GUI.backgroundColor;
            if (hasError) GUI.backgroundColor = new Color(1f, 0.8f, 0.8f);
            EditorGUILayout.BeginVertical(EditorStyles.helpBox);
            GUI.backgroundColor = previous;

            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField("#" + (index + 1), EditorStyles.boldLabel, GUILayout.Width(28f));

            var types = new List<string>(SkillEditorEvent.KnownTypes);
            var isKnown = Array.IndexOf(SkillEditorEvent.KnownTypes, evt.Type) >= 0;
            if (!isKnown && !string.IsNullOrEmpty(evt.Type)) types.Add(evt.Type);
            types.Add("自定义…");
            var current = types.IndexOf(evt.Type);
            if (current < 0) current = types.Count - 1;
            var picked = EditorGUILayout.Popup(current, types.ToArray(), GUILayout.Width(110f));
            if (picked != current)
                evt.Type = picked < SkillEditorEvent.KnownTypes.Length
                    ? SkillEditorEvent.KnownTypes[picked]
                    : (picked == types.Count - 1 ? "custom" : types[picked]);

            EditorGUILayout.LabelField("at", GUILayout.Width(20f));
            evt.At = SkillEditorModel.RoundForEdit(EditorGUILayout.FloatField((float)evt.At, GUILayout.Width(60f)));

            GUILayout.FlexibleSpace();
            if (GUILayout.Button("删除事件", GUILayout.Width(80f))) deleteEvent = index;
            EditorGUILayout.EndHorizontal();

            if (string.IsNullOrEmpty(evt.Type))
                EditorGUILayout.HelpBox("事件类型不能为空。", MessageType.Error);

            var known = new HashSet<string>(SkillEditorEvent.KnownArgKeys(evt.Type));
            switch (evt.Type)
            {
                case "playAnim":
                    DrawStringArg(evt, "clip", "动画状态名（Animator.Play 用的状态名）");
                    break;
                case "hitbox":
                    DrawFloatArg(evt, "radius", "命中半径");
                    DrawFloatArg(evt, "forwardOffset", "前向偏移");
                    DrawIntArg(evt, "damage", "伤害");
                    DrawIntArg(evt, "maxTargets", "最大目标数");
                    break;
                case "vfx":
                    DrawStringArg(evt, "id", "特效 id");
                    break;
                case "move":
                    DrawFloatArg(evt, "distance", "位移距离");
                    DrawFloatArg(evt, "duration", "位移时长（秒）");
                    break;
                default:
                    EditorGUILayout.LabelField("提示：自定义事件类型，参数在下方「其他参数」里编辑。", EditorStyles.miniLabel);
                    break;
            }

            var extras = new List<int>();
            for (var k = 0; k < evt.Args.Count; k++)
                if (!known.Contains(evt.Args[k].Key)) extras.Add(k);

            if (extras.Count > 0 || evt.Type == "custom")
            {
                _showExtraArgs = EditorGUILayout.Foldout(_showExtraArgs, "其他参数（" + extras.Count + "）");
                if (_showExtraArgs || evt.Type == "custom")
                {
                    for (var k = 0; k < evt.Args.Count; k++)
                    {
                        if (known.Contains(evt.Args[k].Key)) continue;
                        if (DrawArgRow(evt, k, evtPath)) k--;
                    }
                    if (GUILayout.Button("+ 添加参数", GUILayout.Width(100f)))
                        evt.Args.Add(new SkillEditorArg("key", SkillJsonValue.FromString("value")));
                }
            }

            if (!evt.HasArgs && evt.Args.Count == 0)
            {
                if (GUILayout.Button("添加 args（当前事件没有 args 字段）", GUILayout.Width(220f)))
                    evt.HasArgs = true;
            }

            EditorGUILayout.EndVertical();
        }

        /// <summary>返回 true 表示本行被删除（调用方需要回退索引）。</summary>
        bool DrawArgRow(SkillEditorEvent evt, int index, string evtPath)
        {
            var arg = evt.Args[index];
            var deleted = false;
            EditorGUILayout.BeginHorizontal();
            arg.Key = EditorGUILayout.TextField(arg.Key, GUILayout.Width(120f));
            if (arg.Value == null) arg.Value = SkillJsonValue.FromString("");

            switch (arg.Value.Kind)
            {
                case SkillJsonKind.Number:
                    var number = SkillEditorModel.RoundForEdit(EditorGUILayout.FloatField((float)arg.Value.NumberValue));
                    arg.Value = SkillJsonValue.FromNumber(number, arg.Value.Integer);
                    EditorGUILayout.LabelField("数字", EditorStyles.miniLabel, GUILayout.Width(30f));
                    break;
                case SkillJsonKind.String:
                    arg.Value = SkillJsonValue.FromString(EditorGUILayout.TextField(arg.Value.StringValue ?? ""));
                    EditorGUILayout.LabelField("字符串", EditorStyles.miniLabel, GUILayout.Width(42f));
                    break;
                case SkillJsonKind.Bool:
                    arg.Value = SkillJsonValue.FromBool(EditorGUILayout.Toggle(arg.Value.BoolValue, GUILayout.Width(20f)));
                    EditorGUILayout.LabelField("布尔", EditorStyles.miniLabel, GUILayout.Width(30f));
                    break;
                default:
                    EditorGUILayout.LabelField("（" + SkillJsonValue.KindName(arg.Value.Kind) + "，运行时只能读 string/number/bool）",
                        EditorStyles.miniLabel);
                    break;
            }

            if (GUILayout.Button("×", GUILayout.Width(24f)))
            {
                evt.Args.RemoveAt(index);
                deleted = true;
            }
            EditorGUILayout.EndHorizontal();
            return deleted;
        }

        void DrawStringArg(SkillEditorEvent evt, string key, string label)
        {
            var path = "args[" + key + "]";
            var value = evt.GetStringArg(key);
            EditorGUILayout.BeginHorizontal();
            var changed = LabeledTextFieldInline(path, label, value, out value);
            if (changed) evt.SetStringArg(key, value);
            EditorGUILayout.EndHorizontal();
        }

        void DrawFloatArg(SkillEditorEvent evt, string key, string label)
        {
            var value = evt.GetNumberArg(key);
            var edited = LabeledFloat("args[" + key + "]", label, value);
            if (!edited.Equals(value)) evt.SetNumberArg(key, edited);
        }

        void DrawIntArg(SkillEditorEvent evt, string key, string label)
        {
            var value = (int)Math.Round(evt.GetNumberArg(key));
            var edited = LabeledInt("args[" + key + "]", label, value);
            if (edited != value) evt.SetNumberArg(key, edited, true);
        }

        // ------------------------------------------------------------------
        // 字段控件（带错误高亮）
        // ------------------------------------------------------------------

        string LabeledTextField(string path, string label, string value)
        {
            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField(label, HasError(path) ? _errorLabelStyle : EditorStyles.label, GUILayout.Width(LabelWidth));
            var edited = EditorGUILayout.TextField(value);
            if (HasError(path)) EditorGUILayout.LabelField("✗", _errorMarkStyle, GUILayout.Width(18f));
            EditorGUILayout.EndHorizontal();
            return edited;
        }

        bool LabeledTextFieldInline(string path, string label, string value, out string edited)
        {
            EditorGUILayout.LabelField(label, HasError(path) ? _errorLabelStyle : EditorStyles.label, GUILayout.Width(LabelWidth));
            edited = EditorGUILayout.TextField(value);
            if (HasError(path)) EditorGUILayout.LabelField("✗", _errorMarkStyle, GUILayout.Width(18f));
            return !string.Equals(edited, value, StringComparison.Ordinal);
        }

        double LabeledFloat(string path, string label, double value)
        {
            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField(label, HasError(path) ? _errorLabelStyle : EditorStyles.label, GUILayout.Width(LabelWidth));
            var edited = SkillEditorModel.RoundForEdit(EditorGUILayout.FloatField((float)value));
            if (HasError(path)) EditorGUILayout.LabelField("✗", _errorMarkStyle, GUILayout.Width(18f));
            EditorGUILayout.EndHorizontal();
            return edited;
        }

        int LabeledInt(string path, string label, int value)
        {
            EditorGUILayout.BeginHorizontal();
            EditorGUILayout.LabelField(label, HasError(path) ? _errorLabelStyle : EditorStyles.label, GUILayout.Width(LabelWidth));
            var edited = EditorGUILayout.IntField(value);
            if (HasError(path)) EditorGUILayout.LabelField("✗", _errorMarkStyle, GUILayout.Width(18f));
            EditorGUILayout.EndHorizontal();
            return edited;
        }
    }
}
#endif
