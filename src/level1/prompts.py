"""Level 1 event extraction prompts (owner name injected dynamically from config.yaml)."""

from __future__ import annotations

from src.config import load_config

PROMPT_VERSION = "l1v2.2-public"

COMMON_RULES = """規則：
1. 只根據紀錄內容整理，不要推測紀錄裡沒有的事，不要套用任何人格或心理框架。
2. 事件依時間排序；一件事跨好幾天可以合併成一個事件；閒聊也要記錄，但可以合併成一個「日常閒聊」事件。整段紀錄都要涵蓋到，不要只寫前半段。
3. people 只放紀錄裡「有寫出名字或暱稱」的不在場對象，名字照原文寫，不要改寫成你猜的本名。
   每一項都必須是 {"name", "type", "context"} 物件；type 從 人、寵物、公眾人物、虛構角色、其他 擇一。
   同一個暱稱可能指不同對象（例如「阿明」可能是朋友也可能是寵物），請依上下文判斷 type，並在 context 寫出判斷線索。
   開頭【注意】列出的人名字很像，但都是不同的人，不可以把他們當成同一人。
   不要把{owner}本人或本段對象放進 people。
4. 沒有寫名字的人（例如：老師、媽媽、同學、室友）放進 roles。
5. evidence 放 1～3 句能佐證的原文短引文，每句 40 字以內；不要引用含 [PASSWORD_REDACTED] 等遮蔽標記的句子。
6. register 從這些語域擇一或自訂新的：casual、banter、deep-talk、support-listening、sharing-enthusiasm、work、work-academic、negotiation-formal、low-energy、public。
7. 使用繁體中文。只輸出一個 JSON 物件，不要有任何其他文字或 markdown。
8. 每個事件的 summary、people、evidence 只能用 date_start～date_end 這幾天裡的對話。
9. 寫清楚是誰說的、誰做的、對誰做的。原文沒有講明的，不要自己補上。"""

SCHEMA = """{
  "pack_summary": "這段期間整體在聊什麼、關係狀態如何（2-4 句）",
  "events": [
    {
      "date_start": "YYYY-MM-DD",
      "date_end": "YYYY-MM-DD",
      "title": "10-20 字的事件標題",
      "summary": "事件經過",
      "self_stance": "{owner}在這件事上的語氣、姿態、想法與做法",
      "peer_response": "OTHER_SIDE的態度與回應",
      "emotion": {"tags": ["例如：日常、支持、衝突、曖昧、傾訴、玩笑…，可自訂"], "note": "情感上值得注意的地方"},
      "register": "語域",
      "people": [{"name": "照原文的名字", "type": "人", "context": "在這件事裡的角色與判斷線索"}],
      "roles": ["沒寫名字的人"],
      "evidence": ["原文短引文"]
    }
  ]
}"""

INTRO = {
    "dm": "你會讀到{owner}與一位對象的真實私訊紀錄（依時間排序）。",
    "group": "你會讀到{owner}所在群組的聊天節錄。節錄只保留{owner}有發言的前後片段，"
             "重點是{owner}在群組裡的參與、態度與互動；其他人彼此的對話只當背景。",
    "posts": "你會讀到{owner}的公開貼文與打卡。請整理成事件，重點是{owner}公開呈現的自己。",
}
OTHER_SIDE = {"dm": "對方", "group": "群組其他人", "posts": "留言或回應者（沒有就寫空字串）"}


def system_prompt(kind: str, owner_name: str | None = None) -> str:
    owner = owner_name or load_config().owner_name
    intro = INTRO[kind].format(owner=owner)
    schema = SCHEMA.replace("OTHER_SIDE", OTHER_SIDE[kind]).replace("{owner}", owner)
    rules = COMMON_RULES.replace("{owner}", owner)
    return f"{intro}\n請整理這段期間發生的事件，只輸出以下格式的 JSON：\n{schema}\n\n{rules}"


def user_prompt(pack: dict, attempt: int = 1) -> str:
    return (
        f"{pack['header']}\n【期間】{pack['start'][:10]} ～ {pack['end'][:10]}\n\n"
        f"{pack['text']}\n\n（處理編號 {pack['pack_id']}-{attempt}）"
    )
