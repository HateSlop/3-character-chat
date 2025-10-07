"""
🎯 챗봇 서비스 - RAG 기반 대화형 AI 구현

이 파일은 서강대학교 신입생 도우미 챗봇 '알로(ARO)'의 핵심 AI 로직을 담당합니다.
OpenAI API, ChromaDB, RAG(Retrieval-Augmented Generation)를 활용한 지능형 응답 생성 시스템입니다.
"""

import os
from pathlib import Path
from dotenv import load_dotenv
import json
from openai import OpenAI
import chromadb

# 환경변수 로드
load_dotenv()

# 프로젝트 루트 경로
BASE_DIR = Path(__file__).resolve().parent.parent


class ChatbotService:
    """
    RAG 기반 챗봇 서비스 클래스
    
    주요 기능:
    - OpenAI Embedding API를 통한 벡터 생성
    - ChromaDB를 이용한 유사도 검색 (RAG)
    - GPT-4o-mini를 통한 응답 생성
    - 텍스트 + 이미지 멀티모달 응답
    """
    
    def __init__(self):
        """
        ChatbotService 초기화
        
        초기화 순서:
        1. OpenAI Client 생성
        2. ChromaDB PersistentClient 생성
        3. 텍스트 컬렉션 생성/로드
        4. 이미지 컬렉션 생성/로드
        5. 데이터 로드 (최초 1회 또는 업데이트 시)
        """
        print("=" * 60)
        print("[ChatbotService] 초기화 시작...")
        print("=" * 60)
        
        # 1. OpenAI Client 초기화
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key or api_key == "your_openai_api_key_here":
            raise ValueError("⚠️ OPENAI_API_KEY 환경 변수를 설정해주세요!")
        
        self.client = OpenAI(api_key=api_key)
        print("✅ OpenAI Client 초기화 완료")
        
        # 2. ChromaDB 경로 설정
        db_path = BASE_DIR / "static" / "data" / "chatbot" / "chardb_embedding"
        db_path.mkdir(parents=True, exist_ok=True)
        print(f"📁 ChromaDB 경로: {db_path}")
        
        # 3. ChromaDB PersistentClient 초기화
        self.chroma_client = chromadb.PersistentClient(path=str(db_path))
        print("✅ ChromaDB Client 초기화 완료")
        
        # 4. 텍스트 컬렉션 생성/로드
        self.text_collection = self.chroma_client.get_or_create_collection(
            name="chatbot_knowledge",
            metadata={"hnsw:space": "cosine"}
        )
        print("✅ 텍스트 컬렉션 로드 완료")
        
        # 5. 이미지 컬렉션 생성/로드
        self.image_collection = self.chroma_client.get_or_create_collection(
            name="chatbot_images",
            metadata={"hnsw:space": "cosine"}
        )
        print("✅ 이미지 컬렉션 로드 완료")
        
        # 6. 설정 로드
        self.config = self._load_config()
        print(f"✅ 챗봇 설정 로드 완료: {self.config.get('name', 'Unknown')}")
        
        # 7. 데이터 로드 (최초 실행 시)
        if self.text_collection.count() == 0:
            print("📚 텍스트 데이터 로드 중...")
            self._load_text_data()
        else:
            print(f"✅ 기존 텍스트 데이터 로드 완료: {self.text_collection.count()}개")
        
        if self.image_collection.count() == 0:
            print("🖼️  이미지 메타데이터 로드 중...")
            self._load_image_metadata()
        else:
            print(f"✅ 기존 이미지 데이터 로드 완료: {self.image_collection.count()}개")
        
        print("=" * 60)
        print("[ChatbotService] 초기화 완료! 🎉")
        print("=" * 60)
    
    
    def _load_config(self) -> dict:
        """
        챗봇 설정 파일 로드
        
        Returns:
            dict: 챗봇 설정 정보
        """
        try:
            config_path = BASE_DIR / "config" / "chatbot_config.json"
            
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            
            return config
        except Exception as e:
            print(f"⚠️ 설정 파일 로드 실패: {e}")
            return {
                "name": "챗봇",
                "system_prompt": {
                    "base": "당신은 친절한 AI 어시스턴트입니다."
                }
            }
    
    
    def _create_embedding(self, text: str) -> list:
        """
        텍스트를 OpenAI Embedding API를 통해 벡터로 변환
        
        Args:
            text: 임베딩할 텍스트
        
        Returns:
            임베딩 벡터 (list of float, 1536차원)
        """
        try:
            response = self.client.embeddings.create(
                model="text-embedding-3-small",  # 1536차원, 비용 효율적
                input=text
            )
            return response.data[0].embedding
        except Exception as e:
            print(f"❌ Embedding 생성 실패: {e}")
            return None
    
    
    def _load_text_data(self):
        """
        static/data/chatbot/chardb_text/ 폴더의 모든 텍스트 파일을 읽어
        임베딩을 생성하고 ChromaDB에 저장
        """
        text_dir = BASE_DIR / "static" / "data" / "chatbot" / "chardb_text"
        
        if not text_dir.exists():
            print(f"⚠️ 텍스트 데이터 폴더가 없습니다: {text_dir}")
            return
        
        documents = []
        metadatas = []
        ids = []
        
        # 모든 .txt 파일 읽기
        txt_files = list(text_dir.glob("*.txt"))
        print(f"📄 {len(txt_files)}개의 텍스트 파일 발견")
        
        for txt_file in txt_files:
            try:
                with open(txt_file, 'r', encoding='utf-8') as f:
                    content = f.read()
                
                # QA 쌍으로 분리 (Q:... A:... 형식)
                qa_pairs = content.split('\n\n')
                
                for idx, qa in enumerate(qa_pairs):
                    if not qa.strip():
                        continue
                    
                    # 문서 ID 생성
                    doc_id = f"{txt_file.stem}_{idx}"
                    
                    # 임베딩 생성
                    embedding = self._create_embedding(qa)
                    if not embedding:
                        continue
                    
                    # ChromaDB에 추가
                    self.text_collection.add(
                        embeddings=[embedding],
                        documents=[qa],
                        metadatas=[{
                            "source": txt_file.name,
                            "type": "qa",
                            "index": idx
                        }],
                        ids=[doc_id]
                    )
                    
                    documents.append(qa)
                    metadatas.append({"source": txt_file.name})
                    ids.append(doc_id)
                    
            except Exception as e:
                print(f"❌ 파일 로드 실패 ({txt_file.name}): {e}")
                continue
        
        print(f"✅ {len(documents)}개의 텍스트 문서 로드 완료")
    
    
    def _load_image_metadata(self):
        """
        image_metadata.json 파일을 읽어 이미지 설명+키워드로
        임베딩을 생성하고 ChromaDB에 저장
        """
        metadata_path = BASE_DIR / "static" / "data" / "chatbot" / "image_metadata.json"
        
        if not metadata_path.exists():
            print(f"⚠️ 이미지 메타데이터 파일이 없습니다: {metadata_path}")
            return
        
        try:
            with open(metadata_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            images = data.get("images", [])
            print(f"🖼️  {len(images)}개의 이미지 메타데이터 발견")
            
            for img in images:
                filename = img.get("filename")
                description = img.get("description", "")
                keywords = img.get("keywords", [])
                category = img.get("category", "general")
                
                # 설명 + 키워드를 결합하여 임베딩 생성
                combined_text = f"{description} {' '.join(keywords)}"
                embedding = self._create_embedding(combined_text)
                
                if not embedding:
                    continue
                
                # ChromaDB에 추가
                self.image_collection.add(
                    embeddings=[embedding],
                    documents=[combined_text],
                    metadatas=[{
                        "filename": filename,
                        "description": description,
                        "category": category
                    }],
                    ids=[filename]
                )
            
            print(f"✅ {len(images)}개의 이미지 메타데이터 로드 완료")
            
        except Exception as e:
            print(f"❌ 이미지 메타데이터 로드 실패: {e}")
    
    
    def _search_similar(self, query: str, top_k: int = 3) -> list:
        """
        쿼리와 유사한 텍스트 문서를 ChromaDB에서 검색
        
        Args:
            query: 사용자 질문
            top_k: 반환할 문서 개수
        
        Returns:
            유사한 문서 리스트 (list of str)
        """
        try:
            # 쿼리 임베딩 생성
            query_embedding = self._create_embedding(query)
            if not query_embedding:
                return []
            
            # ChromaDB 유사도 검색
            results = self.text_collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k
            )
            
            # 결과 파싱
            documents = []
            if results and results['documents'] and len(results['documents']) > 0:
                documents = results['documents'][0]
            
            return documents
            
        except Exception as e:
            print(f"❌ 텍스트 검색 실패: {e}")
            return []
    
    
    def _search_similar_image(self, query: str, top_k: int = 2) -> str:
        """
        쿼리와 유사한 이미지를 ChromaDB에서 검색
        
        Args:
            query: 사용자 질문
            top_k: 검색할 후보 개수
        
        Returns:
            가장 유사한 이미지 파일명 (str) 또는 None
        """
        try:
            # 쿼리 임베딩 생성
            query_embedding = self._create_embedding(query)
            if not query_embedding:
                return None
            
            # ChromaDB 이미지 유사도 검색
            results = self.image_collection.query(
                query_embeddings=[query_embedding],
                n_results=top_k
            )
            
            # 가장 유사한 이미지 반환
            if results and results['metadatas'] and len(results['metadatas'][0]) > 0:
                best_match = results['metadatas'][0][0]
                filename = best_match.get('filename')
                
                if filename:
                    print(f"🖼️  이미지 검색 결과: {filename}")
                    return filename
            
            return None
            
        except Exception as e:
            print(f"❌ 이미지 검색 실패: {e}")
            return None
    
    
    def _build_prompt(self, user_message: str, context_docs: list) -> str:
        """
        시스템 프롬프트 + RAG 컨텍스트 + 사용자 메시지를 결합하여
        최종 프롬프트 생성
        
        Args:
            user_message: 사용자 메시지
            context_docs: RAG 검색 결과 문서 리스트
        
        Returns:
            최종 프롬프트 문자열
        """
        system_prompt_base = self.config.get("system_prompt", {}).get("base", "")
        
        # RAG 컨텍스트 포맷팅
        context = ""
        if context_docs:
            context = "\n\n".join([f"[참고 {i+1}]\n{doc}" for i, doc in enumerate(context_docs)])
        
        # 최종 프롬프트
        if context:
            final_prompt = f"""
{system_prompt_base}

다음은 참고할 수 있는 정보입니다:
{context}

사용자 질문: {user_message}

위 정보를 바탕으로 친절하고 구체적으로 답변해주세요.
"""
        else:
            final_prompt = f"""
{system_prompt_base}

사용자 질문: {user_message}

친절하고 구체적으로 답변해주세요.
"""
        
        return final_prompt
    
    
    def generate_response(self, user_message: str, username: str = "사용자") -> dict:
        """
        최종 응답 생성: RAG 검색 → 프롬프트 구성 → LLM API 호출 → 이미지 검색
        
        Args:
            user_message: 사용자 메시지
            username: 사용자 이름
        
        Returns:
            {
                "reply": str,        # 챗봇 텍스트 응답
                "image": str | None  # 이미지 파일명 (있는 경우)
            }
        """
        try:
            # [1단계] 초기화 메시지 처리
            if user_message.strip().lower() == "init":
                greeting = self.config.get('greeting', '안녕하세요!')
                return {
                    'reply': greeting,
                    'image': None
                }
            
            print("\n" + "=" * 60)
            print(f"[USER] {username}: {user_message}")
            
            # [2단계] 텍스트 RAG 검색
            print(f"🔍 RAG 검색 중...")
            context_docs = self._search_similar(user_message, top_k=3)
            
            if context_docs:
                print(f"✅ {len(context_docs)}개의 관련 문서 발견")
            else:
                print(f"ℹ️  관련 문서 없음 - 일반 대화 모드")
            
            # [3단계] 이미지 RAG 검색
            print(f"🖼️  이미지 검색 중...")
            image_filename = self._search_similar_image(user_message, top_k=2)
            
            # [4단계] 프롬프트 구성
            prompt = self._build_prompt(user_message, context_docs)
            
            # [5단계] OpenAI Chat Completions API 호출
            print(f"🤖 LLM API 호출 중...")
            system_prompt = self.config.get("system_prompt", {}).get("base", "")
            
            response = self.client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": prompt
                    }
                ],
                temperature=0.7,
                max_tokens=500,
                top_p=0.9
            )
            
            # [6단계] 응답 추출
            reply = response.choices[0].message.content
            
            print(f"✅ 응답 생성 완료")
            print(f"[BOT] {reply}")
            if image_filename:
                print(f"🖼️  이미지 첨부: {image_filename}")
            print("=" * 60 + "\n")
            
            # [7단계] 결과 반환
            result = {
                "reply": reply,
                "image": image_filename
            }
            
            return result
            
        except Exception as e:
            print(f"❌ 응답 생성 실패: {e}")
            import traceback
            traceback.print_exc()
            
            return {
                "reply": "죄송해요, 지금은 답변하기 어려워요. 😅 잠시 후 다시 시도해주세요!",
                "image": None
            }


# ============================================================================
# 싱글톤 패턴
# ============================================================================
# ChatbotService 인스턴스를 앱 전체에서 재사용
# (매번 새로 초기화하면 비효율적)

_chatbot_service = None

def get_chatbot_service():
    """
    챗봇 서비스 인스턴스 반환 (싱글톤)
    
    첫 호출 시 인스턴스 생성, 이후 재사용
    """
    global _chatbot_service
    if _chatbot_service is None:
        _chatbot_service = ChatbotService()
    return _chatbot_service


# ============================================================================
# 테스트용 메인 함수
# ============================================================================

if __name__ == "__main__":
    """
    로컬 테스트용
    
    실행 방법:
    python services/chatbot_service.py
    """
    print("챗봇 서비스 테스트")
    print("=" * 50)
    
    service = get_chatbot_service()
    
    # 초기화 테스트
    response = service.generate_response("init", "테스터")
    print(f"초기 응답: {response}")
    
    # 일반 대화 테스트
    response = service.generate_response("안녕하세요!", "테스터")
    print(f"응답: {response}")
