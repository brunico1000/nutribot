# codigo.py
import os
import json
from datetime import datetime
from flask import Flask, render_template, request, session, jsonify
from env import get_github_token

from azure.ai.inference import ChatCompletionsClient
from azure.ai.inference.models import SystemMessage, UserMessage
from azure.core.credentials import AzureKeyCredential

# Config
app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET", "troque_esta_chave_para_producao")

ENDPOINT = "https://models.github.ai/inference"
MODEL = "gpt-4.1"
HISTORY_FILE = "history.jsonl"  


def client_for_token():
    token = get_github_token()
    return ChatCompletionsClient(endpoint=ENDPOINT, credential=AzureKeyCredential(token))


def append_history_record(record: dict):
    try:
        with open(HISTORY_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass  


def call_model(messages, temperature=0.7):
    client = client_for_token()
    resp = client.complete(
        model=f"openai/{MODEL}",
        messages=messages,
        temperature=temperature,
    )
    
    return resp.choices[0].message.content.strip()


def calc_tmb_tdee(sex: str, weight_kg: float, height_cm: float, age: int, activity: str):

    if sex.lower() in ("m", "masculino", "male"):
        tmb = 10 * weight_kg + 6.25 * height_cm - 5 * age + 5
    else:
        tmb = 10 * weight_kg + 6.25 * height_cm - 5 * age - 161

    activity_factors = {
        "sedentario": 1.2,
        "levemente ativo": 1.375,
        "moderadamente ativo": 1.55,
        "muito ativo": 1.725,
        "extremamente ativo": 1.9
    }
    factor = activity_factors.get(activity.lower(), 1.2)
    tdee = tmb * factor
    return round(tmb, 2), round(tdee, 2)


@app.route("/")
def index():
    if "chat_history" not in session:
        session["chat_history"] = [
            {"role": "assistant", "content": (
                "Olá! 👋 Eu sou o NutriBot — seu assistente de nutrição e saúde. "
                "Posso ajudar com planos alimentares, cálculo de calorias, sugestões de refeições e educação nutricional. "
                "Não realizo diagnósticos médicos. Como posso ajudar hoje?"
            )}
        ]
    return render_template("index.html", chat=session["chat_history"])


@app.route("/api/chat", methods=["POST"])
def api_chat():
    data = request.json or {}
    user_text = data.get("message", "").strip()
    temperature = float(data.get("temperature", 0.7))

    if not user_text:
        return jsonify({"error": "mensagem vazia"}), 400

    if "chat_history" not in session:
        session["chat_history"] = []

    session["chat_history"].append({"role": "user", "content": user_text})

    messages = [
        SystemMessage(content=(
            "Você é NutriBot, um especialista em nutrição, saúde e bem-estar. "
            "Responda de forma clara, amigável e baseada em boas práticas nutricionais. "
            "Nunca forneça diagnósticos médicos; dê orientações gerais e recomende consultar profissional quando necessário."
        ))
    ]

    for msg in session["chat_history"]:
        if msg["role"] == "user":
            messages.append(UserMessage(content=msg["content"]))
        else:
            messages.append(SystemMessage(content=msg["content"]))

    try:
        ai_text = call_model(messages, temperature=temperature)
    except Exception as e:
        return jsonify({"error": f"Erro ao chamar modelo: {e}"}), 500

    session["chat_history"].append({"role": "assistant", "content": ai_text})
    session.modified = True

    
    append_history_record({
        "timestamp": datetime.utcnow().isoformat(),
        "user": user_text,
        "assistant": ai_text
    })

    return jsonify({"reply": ai_text})



@app.route("/api/calc", methods=["POST"])
def api_calc():
    data = request.json or {}
    try:
        sex = data.get("sex", "masculino")
        weight = float(data.get("weight"))
        height = float(data.get("height"))
        age = int(data.get("age"))
        activity = data.get("activity", "sedentario")
    except Exception:
        return jsonify({"error": "Parâmetros inválidos"}), 400

    tmb, tdee = calc_tmb_tdee(sex, weight, height, age, activity)

    return jsonify({"tmb": tmb, "tdee": tdee})



@app.route("/api/plan", methods=["POST"])
def api_plan():
    data = request.json or {}
    
    objetivo = data.get("objective", "manter peso")
    calorias = data.get("calories")  # opcional
    preferencias = data.get("preferences", "")
    restricoes = data.get("restrictions", "")

    system_prompt = (
        "Você é NutriBot, um nutricionista digital. Gere um plano alimentar diário simples "
        "com 3 refeições principais e 2 lanches, para o objetivo informado. "
        "Se fornecer calorias, adapte as porções. Seja prático e inclua sugestões de substituições. "
        "Mencione macros aproximados por refeição e notas sobre suplementação opcional."
    )

    user_prompt = (
        f"Objetivo: {objetivo}\n"
        f"Calorias alvo: {calorias or 'não informado'}\n"
        f"Preferências: {preferencias or 'nenhuma'}\n"
        f"Restrições: {restricoes or 'nenhuma'}\n\n"
        "Gere o plano em formato legível com títulos e breve explicação."
    )

    messages = [SystemMessage(content=system_prompt), UserMessage(content=user_prompt)]

    try:
        plan_text = call_model(messages, temperature=0.3)
    except Exception as e:
        return jsonify({"error": f"Erro ao chamar modelo: {e}"}), 500

    # opcional: salvar plano no histórico persistente
    append_history_record({
        "timestamp": datetime.utcnow().isoformat(),
        "action": "generate_plan",
        "objective": objetivo,
        "plan": plan_text
    })

    return jsonify({"plan": plan_text})


# limpar histórico da sessão
@app.route("/api/clear", methods=["POST"])
def api_clear():
    session.pop("chat_history", None)
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(debug=True)
