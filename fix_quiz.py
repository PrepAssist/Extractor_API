import re
with open('/Users/praneeth/Desktop/prepassist/Extractor/app/api/quiz.py', 'r') as f:
    content = f.read()

new_logic = """
        iteration = 0
        import asyncio
        
        while len(all_questions) < 100 and iteration < 5:
            iteration += 1
            print(f"--- Starting Extraction Iteration {iteration} ---")
            
            async def process_chunk(idx, chunk):
                extra_instruction = ""
                if iteration > 1:
                    extra_instruction = "\\n\\nCRITICAL: You are re-reading this text. You MUST generate 30 COMPLETELY NEW and different questions. Focus on obscure details."
                    
                prompt = prompt_template.replace("{language}", language).replace("{chunk}", chunk) + extra_instruction
                
                raw_schema = {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "subject": {"type": "string"},
                            "questionText": {"type": "string"},
                            "options": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string"},
                                        "text": {"type": "string"}
                                    },
                                    "required": ["id", "text"]
                                }
                            },
                            "correctOptionId": {"type": "string"},
                            "explanation": {"type": "string"}
                        },
                        "required": ["subject", "questionText", "options", "correctOptionId", "explanation"]
                    }
                }
                
                try:
                    response = await client.aio.models.generate_content(
                        model='gemini-3.5-flash-lite',
                        contents=prompt,
                        config=genai_types.GenerateContentConfig(
                            response_mime_type="application/json",
                            response_schema=raw_schema,
                            max_output_tokens=8192,
                            safety_settings=[
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_HATE_SPEECH",
                                    threshold="BLOCK_NONE",
                                ),
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_HARASSMENT",
                                    threshold="BLOCK_NONE",
                                ),
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_SEXUALLY_EXPLICIT",
                                    threshold="BLOCK_NONE",
                                ),
                                genai_types.SafetySetting(
                                    category="HARM_CATEGORY_DANGEROUS_CONTENT",
                                    threshold="BLOCK_NONE",
                                ),
                            ]
                        )
                    )
                    
                    raw_results = json_repair.loads(response.text.strip())
                    
                    if isinstance(raw_results, dict) and "results" in raw_results:
                        raw_results = raw_results["results"]
                        
                    if isinstance(raw_results, dict) and "questions" in raw_results:
                        raw_results = raw_results["questions"]
                        
                    chunk_questions = []
                    if isinstance(raw_results, list):
                        for q in raw_results:
                            if not isinstance(q, dict):
                                continue
                                
                            formatted_q = {
                                "subject": q.get("subject", "General"),
                                "questionText": q.get("questionText") or q.get("question") or q.get("text", "Missing Question"),
                                "options": [],
                                "correctOptionId": str(q.get("correctOptionId") or q.get("correct") or q.get("answer", "a")).strip().lower(),
                                "explanation": q.get("explanation") or q.get("reason", "No explanation provided.")
                            }
                            
                            options_list = q.get("options", [])
                            if options_list and isinstance(options_list[0], dict):
                                formatted_q["options"] = [{"id": str(o.get("id", "a")).lower(), "text": str(o.get("text", ""))[:150]} for o in options_list]
                            elif options_list and isinstance(options_list[0], str):
                                formatted_opts = []
                                letters = ['a', 'b', 'c', 'd', 'e', 'f']
                                for i, opt_text in enumerate(options_list):
                                    if i < len(letters):
                                        formatted_opts.append({"id": letters[i], "text": str(opt_text)[:150]})
                                formatted_q["options"] = formatted_opts
                                
                                if len(formatted_q["correctOptionId"]) > 1:
                                    for opt in formatted_opts:
                                        if opt["text"].lower().startswith(formatted_q["correctOptionId"][:2]) or formatted_q["correctOptionId"] in opt["text"].lower():
                                            formatted_q["correctOptionId"] = opt["id"]
                                            break
                            
                            if formatted_q["correctOptionId"].endswith(")"):
                                formatted_q["correctOptionId"] = formatted_q["correctOptionId"][0]
                                
                            if len(formatted_q["correctOptionId"]) > 1 and len(formatted_q["options"]) > 0:
                                formatted_q["correctOptionId"] = formatted_q["options"][0]["id"]
                                
                            chunk_questions.append(formatted_q)
                    return chunk_questions
                except Exception as chunk_ex:
                    print(f"Chunk {idx + 1} failed: {chunk_ex}")
                    return []
            
            # Process chunks in batches of 5 concurrently to avoid rate limits while being fast
            batch_size = 5
            for i in range(0, len(chunks), batch_size):
                if len(all_questions) >= 100:
                    break
                
                batch = chunks[i:i+batch_size]
                print(f"Processing chunks {i+1} to {i+len(batch)} concurrently (Iteration {iteration})...")
                
                tasks = [process_chunk(i+idx, chunk) for idx, chunk in enumerate(batch)]
                results = await asyncio.gather(*tasks)
                
                for res in results:
                    all_questions.extend(res)
                    
                print(f"Total questions so far: {len(all_questions)}")
                
                if len(all_questions) >= 100:
                    break
"""

# We want to replace everything from `iteration = 0` up to `if len(all_questions) == 0:`
import re
# Find the start index
start_idx = content.find('        iteration = 0\n        while len(all_questions) < 100 and iteration < 10:')
end_idx = content.find('        if len(all_questions) == 0:\n            raise ValueError')

if start_idx != -1 and end_idx != -1:
    new_file_content = content[:start_idx] + new_logic + content[end_idx:]
    with open('/Users/praneeth/Desktop/prepassist/Extractor/app/api/quiz.py', 'w') as f:
        f.write(new_file_content)
    print("Success!")
else:
    print("Could not find boundaries", start_idx, end_idx)
