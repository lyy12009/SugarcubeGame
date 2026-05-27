import streamlit as st
import json
import os
import re
import random
import tempfile
import subprocess

# ==============================================================================
# STEP 1: UI 標題與引導說明
# ==============================================================================
st.set_page_config(page_title="專業華語故事生成器-雲端版", layout="wide")

st.title("🌐 專業華語生活模擬遊戲——雲端一鍵生成兵工廠")
st.caption(
    "【雲端運行模式】本系統為無狀態加工廠，不儲存任何人的資料。"
    "編寫完成後請透過左側面板「下載進度 JSON」至您本地電腦；下次繼續寫作時，直接「上傳 JSON」即可恢復進度。"
)

# 系統核心快取初始化
if "word_database" not in st.session_state:
    st.session_state.word_database = {}
if "global_config" not in st.session_state:
    st.session_state.global_config = {"grad_score": 100, "correct_reward": 20}
if "selected_scene" not in st.session_state:
    st.session_state.selected_scene = "銀行 (Bank)"

# ==============================================================================
# STEP 2: 側邊欄：全域數值控制 與 雲端去中心化進度管理（下載/上傳 JSON）
# ==============================================================================
st.sidebar.header("⚙️ 1. 遊戲全域數值控制")
st.session_state.global_config["grad_score"] = st.sidebar.number_input(
    "🎓 畢業所需總積分", value=st.session_state.global_config["grad_score"], min_value=10, step=10,
    help="根據學生編寫的總題數自由調低"
)
st.session_state.global_config["correct_reward"] = st.sidebar.number_input(
    "💎 白天答對獲得分數", value=st.session_state.global_config["correct_reward"], min_value=5, step=5
)

st.sidebar.markdown("---")
st.sidebar.header("📥 2. 導出當前進度 (下載到個人電腦)")

# 將當前記憶體資料轉為 JSON 字串，供使用者下載離線保存
if st.session_state.word_database:
    payload_to_download = {
        "config": st.session_state.global_config,
        "database": st.session_state.word_database
    }
    json_string = json.dumps(payload_to_download, ensure_ascii=False, indent=2)
    st.sidebar.download_button(
        label="💾 點我下載故事進度 JSON",
        data=json_string,
        file_name="story_progress.json",
        mime="application/json",
        help="將當前編寫的所有劇情打包下載到您自己的電腦保存"
    )
else:
    st.sidebar.info("暫存庫目前空無一物，請先追加劇情才能導出存檔。")

st.sidebar.markdown("---")
st.sidebar.header("📤 3. 匯入歷史進度 (上傳 JSON 續寫)")

uploaded_file = st.sidebar.file_uploader("請選擇您電腦中的 story_progress.json", type=["json"])
if uploaded_file is not None:
    try:
        loaded_payload = json.load(uploaded_file)
        st.session_state.global_config = loaded_payload.get("config", st.session_state.global_config)
        st.session_state.word_database = loaded_payload.get("database", {})
        st.sidebar.success("🎉 歷史劇本進度匯入成功！")
        # 匯入成功後立即刷新頁面渲染樹狀圖
        st.rerun()
    except Exception as e:
        st.sidebar.error(f"解析存檔失敗，請確認檔案格式是否正確：{str(e)}")

# ==============================================================================
# STEP 3: 輸入端點（定向淨空與場景防重置鎖定）
# ==============================================================================
st.header("✍️ 第一階段：按故事順序追加劇情與問題")

scenes_list = ["銀行 (Bank)", "移民局 (Immigration)", "宿舍 (Dormitory)", "圖書館 (Library)", "教室 (Classroom)", "夜市 (Night_Market)", "餐廳 (Restaurant)"]

try:
    default_scene_index = scenes_list.index(st.session_state.selected_scene)
except ValueError:
    default_scene_index = 0

with st.form("story_node_form", clear_on_submit=False):
    scene = st.selectbox("📍 1. 選擇場景位置", scenes_list, index=default_scene_index)
    scene_key = scene.split(" ")[0]
    
    current_count = len(st.session_state.word_database.get(scene_key, []))
    st.markdown(f"🔔 *目前該場景已累積 **{current_count}** 段情境。本次輸入將自動被識別為第 **{current_count + 1}** 順位情境。*")

    story_text = st.text_area(
        "📖 2. 本段純劇情敘事 (Pure Narrative)",
        placeholder="例如：你走到銀行櫃檯，理專熱心地向你打招呼，並遞出一份文件，希望你確認上個月的交易紀錄...",
        height=120, key="txt_story"
    )
    
    context_input = st.text_area(
        "🎯 3. 劇戶延伸問題 (含有括號答案)",
        placeholder="格式範例：這是您上個月的信用卡(對帳單)，請核對上面標示的消費明細。\n（系統會自動將括號文字替換成空格，並判定為唯一正確答案）",
        height=80, key="txt_context"
    )
    
    st.write("📋 4. 設計三個與正確答案競爭的【干擾項】")
    c1, c2, c3 = st.columns(3)
    distractor_1 = c1.text_input("干擾項 1", placeholder="例如：收據", key="txt_d1")
    distractor_2 = c2.text_input("干擾項 2", placeholder="例如：發票", key="txt_d2")
    distractor_3 = c3.text_input("干擾項 3", placeholder="例如：匯款單", key="txt_d3")
    
    submit_node = st.form_submit_button("➕ 依序追加此段劇情至該場景")

if submit_node:
    if story_text and context_input and distractor_1 and distractor_2 and distractor_3:
        match = re.search(r'[\(（]([^）\)]+)[\)）]', context_input)
        
        if not match:
            st.error("❌ 格式錯誤：『延伸問題』中找不到被括號 () 包覆的正確生詞答案！")
        else:
            extracted_word = match.group(1)
            twine_question_text = re.sub(r'[\(（][^）\)]+[\)）]', '____', context_input)
            
            if scene_key not in st.session_state.word_database:
                st.session_state.word_database[scene_key] = []
            
            node_id = f"{scene_key}_{len(st.session_state.word_database[scene_key]) + 1}"
            
            all_options = [extracted_word, distractor_1, distractor_2, distractor_3]
            random.shuffle(all_options)
            
            new_node = {
                "id": node_id, "word": extracted_word,        
                "story_text": story_text, "context": twine_question_text,
                "correct_text": extracted_word, "options": all_options
            }
            
            st.session_state.word_database[scene_key].append(new_node)
            st.session_state.selected_scene = scene
            
            # 定向淨空輸入框
            st.session_state.txt_story = ""
            st.session_state.txt_context = ""
            st.session_state.txt_d1 = ""
            st.session_state.txt_d2 = ""
            st.session_state.txt_d3 = ""
            
            st.success(f"✅ 成功寫入！目前【{scene_key}】故事鏈已延長至 {len(st.session_state.word_database[scene_key])} 段。")
            st.rerun()
    else:
        st.error("❌ 欄位未填寫完整，系統拒絕殘缺的故事資料。")

# 可視化劇情樹狀圖
if st.session_state.word_database:
    st.subheader("📊 當前多場景連續劇情鏈（暫存狀態）")
    for s_name, s_list in st.session_state.word_database.items():
        chain_visual = " ➔ ".join([f"[{idx+1}. {item['word']}]" for idx, item in enumerate(s_list)])
        st.markdown(f"**{s_name} 線性敘事鏈：** {chain_visual}")
    
    with st.expander("🔍 檢視完整底層 JSON 資料"):
        st.json(st.session_state.word_database)
        
    if st.button("🗑️ 記憶體完全清空"):
        st.session_state.word_database = {}
        st.session_state.selected_scene = "銀行 (Bank)"
        st.rerun()

# ==============================================================================
# STEP 4: SUGARCUBE 核心底層骨架（純字串）
# ==============================================================================
TWEE_TEMPLATE = """
:: StoryTitle
留學生生存模擬器

:: StoryInit
<<set $maxStamina = 100>>
<<set $stamina = $maxStamina>>
<<set $day = 1>>
<<set $score = 0>>
<<set $gradScore = TARGET_GRAD_SCORE>>
<<set $reward = TARGET_CORRECT_REWARD>>
<<set $memoryCard = []>>
<<set $learnedWords = []>>
<<set $currentScene = "">>
<<set $currentWordIndex = 0>>

:: StoryCaption
=== 📊 留學生生存狀態 ===
📅 **第 <<print $day>> 天**
🎯 **學分積分：** <<print $score>> / <<print $gradScore>>
⚡ **體力殘值：** <<print $stamina>> / <<print $maxStamina>>
📥 **夜間待辦記憶卡：** <<print $memoryCard.length>> 個詞彙
---------------------------------
<<if $stamina <= 30>>@@color:orange;⚠️ 警告：體力過低，請考慮回宿舍。@@<</if>>

:: StoryScript [script]
Macro.add('checkStamina', {
    handler: function () {
        if (State.variables.stamina <= 0) {
            State.variables.stamina = 0;
            Engine.play("Night_ForcedReturn");
        }
    }
});

setup.getWordById = function(scene, index) {
    if(setup.wordDatabase[scene] && setup.wordDatabase[scene][index]) {
        return setup.wordDatabase[scene][index];
    }
    return null;
};

:: Start
你隻身來到這座城市留學。
這裡的每一步都是實戰，不論是去銀行開戶還是去移民局辦簽證，你都必須精準掌握專業術語。
若白天實戰答對，可獲得 **$reward 分** 且無須複習；
若白天不幸答錯，詞彙將記入**夜間記憶卡**，睡前必須補考通過，且會付出**扣除明日體力上限 5 點**的代價。
積分達到 **$gradScore 分** 即可順利畢業。

<<link "開始你的留學生涯" "Map_Hub">><</link>>

:: Map_Hub
<<if $stamina <= 0>>
    <<goto "Night_ForcedReturn">>
<</if>>
你站在城市十字路口。今天你要去哪裡實戰你的專業華語？

<<link "🚪 回宿舍 (進入夜間結算)" "Dormitory_Night">><</link><br>
<<if setup.wordDatabase["銀行"]>><<link "🏦 前往 銀行" "Scene_Router">><<set $currentScene = "銀行" >><<set $currentWordIndex = 0>><</link>><br><</if>>
<<if setup.wordDatabase["移民局"]>><<link "🛃 前往 移民局" "Scene_Router">><<set $currentScene = "移民局" >><<set $currentWordIndex = 0>><</link>><br><</if>>
<<if setup.wordDatabase["宿舍"]>><<link "🚪 前往 宿舍場景事件" "Scene_Router">><<set $currentScene = "宿舍" >><<set $currentWordIndex = 0>><</link>><br><</if>>
<<if setup.wordDatabase["圖書館"]>><<link "📚 前往 圖書館" "Scene_Router">><<set $currentScene = "圖書館" >><<set $currentWordIndex = 0>><</link>><br><</if>>
<<if setup.wordDatabase["教室"]>><<link "🏫 前往 教室" "Scene_Router">><<set $currentScene = "教室" >><<set $currentWordIndex = 0>><</link>><br><</if>>
<<if setup.wordDatabase["夜市"]>><<link "⛼ 前往 夜市" "Scene_Router">><<set $currentScene = "夜市" >><<set $currentWordIndex = 0>><</link>><br><</if>>
<<if setup.wordDatabase["餐廳"]>><<link "🍽️ 前往 餐廳" "Scene_Router">><<set $currentScene = "餐廳" >><<set $currentWordIndex = 0>><</link>><br><</if>>

:: Scene_Router
<<set _data = setup.getWordById($currentScene, $currentWordIndex)>>
<<if _data is null>>
    這個場景的所有線性劇情今天已經全部体验完畢。
    <<link "返回城市地圖" "Map_Hub">><</link>>
<<else>>
    <<if $learnedWords.contains(_data.id) or $memoryCard.contains(_data.id)>>
        <<set $currentWordIndex += 1>><<goto "Scene_Router">>
    <<else>>
        <<goto "Scene_Gameplay">>
    <</if>>
<</if>>

:: Scene_Gameplay
<<set _data = setup.getWordById($currentScene, $currentWordIndex)>>
<<set $stamina -= 20>><<checkStamina>>
📍 **場景：$currentScene (第 <<print $currentWordIndex + 1>> 段連續情境)**
--------------------------------------------------
<<print _data.story_text>>

--------------------------------------------------
**【延伸語境思考】**
" <<print _data.context>> "

<<for _i = 0; _i < _data.options.length; _i++>>
    <<capture _i>>
        <<link `_data.options[_i]` "Scene_Resolution">>
            <<set $chosen = _data.options[_i]>>
        <</link>>
    <</capture>>
<</for>>

:: Scene_Resolution
<<set _data = setup.getWordById($currentScene, $currentWordIndex)>>
<<if $chosen is _data.correct_text>>
    🟢 @@color:green;【實戰成功】@@ 你精準理解了該領域的邏輯！
    獲得學分 $reward 分。該詞彙無須進入夜間記憶卡。
    <<set $score += $reward>>
    <<run $learnedWords.push(_data.id)>>
<<else>>
    🔴 @@color:red;【實戰失敗】@@ 語意模糊！你未能做出合乎邏輯的精準抉擇。
    該生詞（<<print _data.word>>）將強制打入**夜間記憶卡**，留待睡前補考。
    <<run $memoryCard.push(_data.id)>>
<</if>>

<<set $currentWordIndex += 1>>
<<set _nextData = setup.getWordById($currentScene, $currentWordIndex)>>
<<if _nextData isnot null>>
    <<link "➔ 繼續推進此場景的下一段情境" "Scene_Router" >><</link>>
<<else>>
    此處的劇情暫時告一段落。
    <<link "返回城市地圖" "Map_Hub" >><</link>>
<</if>>

:: Night_ForcedReturn
@@color:red;🚨 【物理極限】體力已徹底耗盡！你眼前發黑，被救護車強制送回宿舍。@@
<<link "進入夜間宿舍結算" "Dormitory_Night" >><</link>>

:: Dormitory_Night
你疲憊地回到宿舍桌前。
<<if $memoryCard.length is 0>>
    🎉 太棒了！你今天白天的實戰全部正確。今晚沒有債務，可以安心睡個好覺。
    <<link "熄燈睡覺，迎接明天" "Next_Day">><</link>>
<<else>>
    📋 白天的失誤演變成了債務。你現在腦中有 **<<print $memoryCard.length>>** 個未釐清的專業術語。
    如果不將它們徹底搞懂，你將陷入失眠迴圈。
    <<link "開啟檯燈，開始夜間克漏字補考" "Night_Review_Loop">><</link>>
<</if>>

:: Night_Review_Loop
<<if $memoryCard.length > 0>>
    <<set _targetId = $memoryCard[0]>>
    <<set _found = false>>
    <<for _scene, _list range setup.wordDatabase>>
        <<for _j = 0; _j < _list.length; _j++>>
            <<if _list[_j].id is _targetId>>
                <<set _wordData = _list[_j]>>
                <<set _found = true>>
            <</if>>
        <</for>>
    <</for>>
    
    【🌙 夜間極限補考】
    請重新審視這個導致你白天失敗的專業語境，選出正確詞彙：
    
    " <<print _wordData.context>> "
    
    <<for _k = 0; _k < _wordData.options.length; _k++>>
        <<capture _k>>
            <<link `_wordData.options[_k]` "Night_Resolution">>
                <<set $chosenNight = _wordData.options[_k]>>
                <<set _currentDataRef = _wordData>>
            <</link>>
        <</capture>>
    <</for>>
<<else>>
    恭喜！今晚的所有專業術語已全部通過邏輯驗證。
    <<link "躺上床睡覺" "Next_Day"><</link>>
<</if>>

:: Night_Resolution
<<if $chosenNight is _currentDataRef.correct_text>>
    🟢 @@color:green;【補考通過】@@ 你終於釐清了因果律。
    獲得基礎學分 3 分。
    <<set $score += 3>>
    <<run $learnedWords.push(_currentDataRef.id)>>
    <<run $memoryCard.shift()>>
<<else>>
    🔴 @@color:red;【補考失敗】@@ 邏輯依然混亂！
    熬夜引發物理反噬：**明日起始體力扣除 5 點**。
    <<set $maxStamina -= 5>>
<</if>>

<<link "繼續處理下一題" "Night_Review_Loop" >><</link>>

:: Next_Day
<<set $day += 1>>
<<set $stamina = $maxStamina>>
<<if $maxStamina < 20>>
    <<set $stamina = 20>> 
<</if>>
晨光破曉。這是你來到異國的第 <<print $day>> 天。
<<if $score >= $gradScore>>
    <<goto "Graduation_Ending">>
<<else>>
    <<link "推開宿舍大門，開始新的一天" "Map_Hub"><</link>>
<</if>>

:: Graduation_Ending
👑 🎓 【輝煌終局：跨領域邏輯大師】
你的學分積分達到了 <<print $score>> 分，成功跨越了 $gradScore 分的畢業門檻！
你成功掌握了所有場景背後的專業華語因果模型。恭喜畢業！
"""

# ==============================================================================
# STEP 5: 沙盒鍛造打包管線 (相容雲端 Linux 與本地 Windows 環境)
# ==============================================================================
st.header("🚀 第二階段：沙盒鍛造與一鍵輸出")

if st.button("🔥 開始一鍵鍛造單一 HTML 遊戲檔案"):
    if not st.session_state.word_database:
        st.error("暫存庫中沒有任何資料，請先輸入劇情或由左側上傳歷史進度。")
    else:
        with st.spinner("沙盒正在部署、注入全域 JSON、執行 Tweego 打包..."):
            try:
                with tempfile.TemporaryDirectory() as temp_dir:
                    src_dir = os.path.join(temp_dir, "src")
                    os.makedirs(src_dir)
                    
                    json_db = json.dumps(st.session_state.word_database, ensure_ascii=False, indent=2)
                    js_content = f"/* 雲端資料庫 */\nsetup.wordDatabase = {json_db};\n"
                    
                    with open(os.path.join(src_dir, "database.js"), "w", encoding="utf-8") as f:
                        f.write(js_content)
                        
                    twee_filled = TWEE_TEMPLATE.replace("TARGET_GRAD_SCORE", str(st.session_state.global_config["grad_score"]))\
                                                 .replace("TARGET_CORRECT_REWARD", str(st.session_state.global_config["correct_reward"]))
                    
                    with open(os.path.join(src_dir, "core_logic.twee"), "w", encoding="utf-8") as f:
                        f.write(twee_filled)
                    
                    output_html_path = os.path.join(temp_dir, "game.html")
                    
                    current_working_dir = os.getcwd()
                    
                    # 雲端相容性關鍵：動態判定執行檔檔名
                    if os.name == 'nt':
                        tweego_binary = os.path.join(current_working_dir, "tweego.exe")
                    else:
                        tweego_binary = os.path.join(current_working_dir, "tweego") # Linux 雲端環境
                    
                    storyformats_dir = os.path.join(current_working_dir, "storyformats")
                    
                    if os.path.exists(tweego_binary) and os.name != 'nt':
                        os.chmod(tweego_binary, 0o755) # 給予 Linux 執行權限
                    
                    cmd = [tweego_binary, "-f", "sugarcube-2", src_dir, "-o", output_html_path]
                    
                    env = os.environ.copy()
                    env["TWEEGO_PATH"] = storyformats_dir
                    
                    process = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
                    
                    if process.returncode == 0 and os.path.exists(output_html_path):
                        with open(output_html_path, "rb") as html_file:
                            html_bytes = html_file.read()
                        
                        st.success("🎉 雲端鍛造完成！故事網頁成功生成。")
                        st.download_button(
                            label="💾 下載最終網頁遊戲 (Student_Sim_Game.html)",
                            data=html_bytes,
                            file_name="Student_Sim_Game.html",
                            mime="text/html"
                        )
                    else:
                        st.error("❌ 鍛造爐報錯！伺服器缺少 Tweego 執行檔或格式夾。")
                        st.code(process.stderr)
                        
            except Exception as e:
                st.error(f"💥 嚴重系統中斷：{str(e)}")