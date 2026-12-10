import io
import re
import base64
import streamlit as st
from streamlit_drawable_canvas import st_canvas
from PIL import Image
import numpy as np
from gigachat import GigaChat
from gigachat.models import Chat, Messages, MessagesRole

# --- 1. НАСТРОЙКИ API ---
# Вставь сюда свой Authorization Key из личного кабинета GigaChat
GIGACHAT_AUTH_KEY = "MDFhMjVmZjQtZDdjZC03MGQ0LTgzNDItY2RhOTI0NGZkYTk0OjEzNGFjZGUzLTY1ZjItNGMxNC1hMmUyLWJlNzI3NWUwZjEyNw=="

st.set_page_config(page_title="Сотворчество человека и машины", layout="wide")
st.title("🎨 Сотворчество человека и машины (GigaChat + Kandinsky)")

if "ВСТАВЬ" in GIGACHAT_AUTH_KEY or not GIGACHAT_AUTH_KEY:
    st.warning("⚠️ Вставь свой Authorization Key от GigaChat в переменную GIGACHAT_AUTH_KEY!")
    st.stop()

# --- 2. ИНТЕРФЕЙС ПРИЛОЖЕНИЯ ---
col_canvas, col_result, col_chat = st.columns([1.1, 1.1, 1])

with col_canvas:
    st.subheader("1. Твой набросок")
    c1, c2, c3 = st.columns(3)
    with c1:
        stroke_width = st.slider("Толщина:", 1, 25, 6)
    with c2:
        stroke_color = st.color_picker("Цвет:", "#000000")
    with c3:
        drawing_mode = st.selectbox("Инструмент:", ("freedraw", "line", "rect", "circle"))

    canvas_result = st_canvas(
        fill_color="rgba(255, 165, 0, 0.3)",
        stroke_width=stroke_width,
        stroke_color=stroke_color,
        background_color="#FFFFFF",
        height=400,
        width=400,
        drawing_mode=drawing_mode,
        return_image_data=True,
        key="canvas",
    )

with col_result:
    st.subheader("2. Совместный арт")
    if "generated_image" in st.session_state and st.session_state.generated_image is not None:
        st.image(
            st.session_state.generated_image,
            caption="Результат сотворчества (Kandinsky в GigaChat)",
            use_container_width=True
        )
    else:
        st.info("Нарисуй эскиз слева и напиши в чат, как нейросеть должна его доработать или развить.")

with col_chat:
    st.subheader("3. Чат с соавтором")

    if "messages" not in st.session_state:
        st.session_state.messages = [
            {"role": "assistant",
             "content": "Привет! Нарисуй что-нибудь на холсте слева и напиши, во что нам это превратить."}
        ]

    chat_container = st.container(height=340)
    with chat_container:
        for msg in st.session_state.messages:
            with st.chat_message(msg["role"]):
                st.write(msg["content"])

    if user_prompt := st.chat_input("Например: модернизируй рисунок или сделай из него акварель..."):
        st.session_state.messages.append({"role": "user", "content": user_prompt})
        with chat_container:
            with st.chat_message("user"):
                st.write(user_prompt)

        if canvas_result.image_data is not None:
            with st.spinner("GigaChat изучает твой эскиз и рисует через Kandinsky..."):
                try:
                    # Переводим холст в картинку JPEG с обязательным указанием имени файла
                    img_array = canvas_result.image_data.astype(np.uint8)
                    pil_image = Image.fromarray(img_array).convert("RGB")
                    img_byte_arr = io.BytesIO()
                    pil_image.save(img_byte_arr, format="JPEG")
                    img_byte_arr.name = "sketch.jpg"
                    img_byte_arr.seek(0)

                    with GigaChat(
                            credentials=GIGACHAT_AUTH_KEY,
                            model="GigaChat-3-Ultra",
                            verify_ssl_certs=False,
                            timeout=120
                    ) as giga:
                        # 1. Загружаем эскиз с холста на сервер GigaChat
                        uploaded_file = giga.upload_file(img_byte_arr)

                        # 2. ШАГ А: GigaChat смотрит на рисунок и формирует описание для генератора
                        vision_prompt = (
                            "Ты — ИИ-художник и соавтор. Внимательно посмотри на прикрепленный эскиз пользователя "
                            "и прочитай его пожелание. Верни ответ строго в две строки без лишних символов:\n"
                            "Строка 1: Дружелюбный комментарий пользователю (что ты увидел на наброске и как улучшишь).\n"
                            "Строка 2: Подробный запрос для нейросети-художника, обязательно начинающийся со слова «Нарисуй...», "
                            "который детально описывает сюжет с эскиза с учетом пожелания пользователя."
                        )

                        vision_payload = Chat(
                            messages=[
                                Messages(role=MessagesRole.SYSTEM, content=vision_prompt),
                                Messages(
                                    role=MessagesRole.USER,
                                    content=user_prompt,
                                    attachments=[uploaded_file.id_]
                                )
                            ]
                        )
                        vision_response = giga.chat(vision_payload)
                        raw_text = vision_response.choices[0].message.content.strip()

                        lines = [line.strip() for line in raw_text.split("\n") if line.strip()]
                        chat_reply = lines[0] if len(lines) > 0 else "Отличный набросок! Сейчас доработаю."
                        draw_prompt = lines[-1] if len(lines) > 1 else f"Нарисуй {user_prompt}"
                        if not draw_prompt.lower().startswith("нарисуй"):
                            draw_prompt = f"Нарисуй {draw_prompt}"

                        # 3. ШАГ Б: Вызываем встроенный Kandinsky (text2image) по готовому описанию
                        draw_payload = Chat(
                            messages=[
                                Messages(role=MessagesRole.USER, content=draw_prompt)
                            ],
                            function_call="auto"
                        )
                        draw_response = giga.chat(draw_payload)
                        draw_content = draw_response.choices[0].message.content

                        # 4. Извлекаем ID сгенерированной картинки и скачиваем её
                        img_match = re.search(r'<img[^>]+src="([^"]+)"', draw_content)
                        if img_match:
                            file_id = img_match.group(1)
                            image_data = giga.get_image(file_id)
                            img_bytes = base64.b64decode(image_data.content)
                            final_image = Image.open(io.BytesIO(img_bytes))

                            st.session_state.generated_image = final_image
                            clean_reply = f"{chat_reply}\n\n*(Итоговый запрос для Kandinsky: «{draw_prompt}»)*"
                        else:
                            clean_reply = f"{chat_reply}\n\n*(Не удалось получить картинку: {draw_content})*"

                    st.session_state.messages.append({"role": "assistant", "content": clean_reply})
                    st.rerun()

                except Exception as e:
                    error_msg = f"Ошибка при работе с GigaChat API: {e}"
                    st.session_state.messages.append({"role": "assistant", "content": error_msg})
                    with chat_container:
                        with st.chat_message("assistant"):
                            st.error(error_msg)
