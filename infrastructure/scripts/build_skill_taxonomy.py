"""Regenerates backend/app/services/skills/taxonomy.json (the curated skill taxonomy).

Run: python infrastructure/scripts/build_skill_taxonomy.py
Edit the lists below rather than the JSON by hand.
"""

import json
from pathlib import Path

S: list[dict] = []


def add(display, cat, aliases=(), case=False, section_only=False, name=None):
    S.append(
        {
            "name": (name or display).lower(),
            "display": display,
            "category": cat,
            "aliases": list(aliases),
            "case_sensitive": case,
            "skills_section_only": section_only,
        }
    )


for d, a in [("Python", ["python3"]), ("Java", []), ("JavaScript", ["js", "ecmascript"]), ("TypeScript", ["ts"]),
             ("C++", ["cpp"]), ("C#", ["csharp"]), ("Kotlin", []), ("Ruby", []), ("PHP", []),
             ("Scala", []), ("Dart", []), ("SQL", []), ("Bash", ["shell scripting"]), ("MATLAB", []), ("Solidity", []),
             ("HTML", ["html5"]), ("CSS", ["css3"]), ("Perl", []), ("Haskell", []), ("Elixir", [])]:
    add(d, "language", a)
add("Go", "language", ["golang"], case=True, section_only=True)
add("Swift", "language", [], case=True)
add("Rust", "language", [], case=True)
add("Julia", "language", [], case=True, section_only=True)
add("R", "language", [], case=True, section_only=True)
add("C", "language", [], case=True, section_only=True)

for d, a in [("FastAPI", []), ("Django", []), ("Flask", []), ("Spring Boot", ["springboot"]),
             ("Node.js", ["nodejs"]), ("Express.js", ["expressjs"]), ("NestJS", ["nest.js"]),
             ("Ruby on Rails", ["rails"]), ("Laravel", []), ("ASP.NET", ["asp.net core"]), (".NET", ["dotnet", ".net core"]),
             ("Gin", []), ("GraphQL", []), ("gRPC", []), ("REST APIs", ["rest api", "restful apis", "restful api", "restful"]),
             ("Microservices", ["microservice"]), ("WebSockets", ["websocket", "socket.io"]), ("Celery", []),
             ("SQLAlchemy", []), ("Pydantic", []), ("Hibernate", []), ("Prisma", []), ("Mongoose", [])]:
    add(d, "backend", a)
add("Spring", "backend", ["spring framework"], case=True, section_only=True)
add("Express", "backend", [], case=True, section_only=True, name="express (framework)")
add("Node", "backend", [], case=True, section_only=True, name="node (runtime)")

for d, a in [("React", ["react.js", "reactjs"]), ("Next.js", ["nextjs"]), ("Vue.js", ["vuejs"]), ("Angular", ["angularjs"]),
             ("Svelte", []), ("Redux", ["redux toolkit"]), ("Tailwind CSS", ["tailwind", "tailwindcss"]), ("Bootstrap", []),
             ("jQuery", []), ("React Native", []), ("Flutter", []), ("Vite", []), ("Webpack", []), ("Three.js", ["threejs"]),
             ("shadcn/ui", ["shadcn"]), ("Material UI", ["mui"]), ("Android", ["android development"]), ("iOS", [])]:
    add(d, "frontend", a)
add("Vue", "frontend", [], case=True, name="vue (framework)", section_only=True)
add("Figma", "tool", [])
add("Excel", "tool", ["ms excel", "microsoft excel"], case=True)

for d, a in [("PostgreSQL", ["postgres", "psql"]), ("MySQL", []), ("SQLite", []), ("MongoDB", ["mongo"]), ("Redis", []),
             ("Elasticsearch", ["elastic search", "opensearch"]), ("Cassandra", []), ("DynamoDB", []), ("Firebase", ["firestore"]),
             ("Oracle Database", ["oracle db", "oracle sql"]), ("SQL Server", ["mssql", "microsoft sql server"]), ("Neo4j", []),
             ("pgvector", []), ("Pinecone", []), ("ChromaDB", []), ("FAISS", []), ("Supabase", []), ("Snowflake", []), ("BigQuery", [])]:
    add(d, "database", a)

for d, a in [("AWS", ["amazon web services"]), ("Google Cloud", ["gcp", "google cloud platform"]), ("Azure", ["microsoft azure"]),
             ("Docker", ["dockerfile", "docker compose", "docker-compose"]), ("Kubernetes", ["k8s"]), ("Terraform", []), ("Ansible", []),
             ("Jenkins", []), ("GitHub Actions", []), ("GitLab CI", []), ("CI/CD", ["ci cd", "continuous integration"]),
             ("Linux", ["ubuntu", "unix"]), ("Nginx", []), ("Vercel", []), ("Netlify", []), ("Heroku", []),
             ("AWS Lambda", ["lambda functions"]), ("Amazon S3", []), ("EC2", []), ("Prometheus", []), ("Grafana", []),
             ("Kafka", ["apache kafka"]), ("RabbitMQ", []), ("Serverless", [])]:
    add(d, "cloud_devops", a)

for d, a in [("Git", ["github", "gitlab", "version control"]), ("Postman", []), ("Jira", []), ("VS Code", ["vscode"]),
             ("Jupyter", ["jupyter notebook", "jupyterlab"]), ("Pytest", []), ("Jest", []), ("Playwright", []), ("Selenium", []),
             ("Cypress", []), ("JUnit", []), ("Unit Testing", ["unit tests", "tdd", "test-driven development"]), ("Tableau", []),
             ("Power BI", ["powerbi"]), ("Streamlit", []), ("Gradio", [])]:
    add(d, "tool", a)

for d, a in [("Machine Learning", []), ("Deep Learning", []), ("PyTorch", []), ("TensorFlow", []), ("Keras", []),
             ("scikit-learn", ["sklearn", "scikit learn"]), ("Pandas", []), ("NumPy", []), ("SciPy", []), ("Matplotlib", []), ("Seaborn", []),
             ("OpenCV", ["cv2"]), ("Computer Vision", []), ("Natural Language Processing", ["nlp"]), ("Hugging Face", ["huggingface"]),
             ("LangChain", []), ("LangGraph", []), ("LlamaIndex", []), ("Large Language Models", ["llm", "llms"]), ("Prompt Engineering", []),
             ("RAG", ["retrieval-augmented generation", "retrieval augmented generation"]), ("Generative AI", ["genai", "gen ai"]),
             ("CNN", ["convolutional neural networks", "convolutional neural network"]), ("RNN", ["lstm", "recurrent neural networks"]),
             ("Reinforcement Learning", []), ("XGBoost", []), ("LightGBM", []),  ("Hadoop", []),
             ("Airflow", ["apache airflow"]), ("dbt", []), ("MLflow", []), ("Data Analysis", ["data analytics"]), ("Data Visualization", []),
             ("Statistics", ["statistical analysis"]), ("Feature Engineering", []), ("Model Deployment", ["mlops"]), ("YOLO", ["yolov5", "yolov8"]),
             ("Embeddings", ["vector embeddings", "sentence transformers", "sentence-transformers"]), ("OpenAI API", []), ("ONNX", [])]:
    add(d, "ml_data", a)
add("Spark", "ml_data", ["pyspark", "apache spark"], case=True)
add("ML", "ml_data", [], case=True, name="ml (abbrev)", section_only=True)

for d, a in [("Data Structures", ["dsa", "data structures and algorithms"]), ("Algorithms", []), ("Object-Oriented Programming", ["oop", "oops"]),
             ("System Design", []), ("Operating Systems", []), ("Computer Networks", []), ("DBMS", ["database management systems"]),
             ("Design Patterns", []), ("Agile", ["scrum"]), ("Authentication", ["jwt", "oauth", "oauth2"]), ("Web Security", ["owasp"]),
             ("Distributed Systems", []), ("Caching", []), ("Multithreading", ["concurrency"])]:
    add(d, "fundamentals", a)

# Abbreviation entries map onto the canonical skill.
CANONICAL = {"express (framework)": "express.js", "node (runtime)": "node.js", "vue (framework)": "vue.js", "ml (abbrev)": "machine learning"}
for s in S:
    if s["name"] in CANONICAL:
        s["canonical"] = CANONICAL[s["name"]]

ROLES = {
    "backend developer": {
        "aliases": ["backend engineer", "back-end developer", "backend software engineer", "api developer", "python developer", "sde backend"],
        "core": ["sql", "rest apis", "git", "data structures", "object-oriented programming"],
        "common": ["python", "java", "node.js", "postgresql", "mysql", "mongodb", "redis", "docker", "fastapi", "django", "spring boot",
                   "express.js", "microservices", "linux", "authentication", "unit testing", "aws", "ci/cd", "system design", "kafka"],
    },
    "ai/ml engineer": {
        "aliases": ["ml engineer", "machine learning engineer", "ai engineer", "ai/ml developer", "applied ml engineer", "llm engineer", "genai engineer"],
        "core": ["python", "machine learning", "deep learning", "git"],
        "common": ["pytorch", "tensorflow", "scikit-learn", "pandas", "numpy", "natural language processing", "computer vision",
                   "large language models", "hugging face", "langchain", "rag", "embeddings", "docker", "sql", "model deployment",
                   "fastapi", "aws", "statistics", "mlflow", "feature engineering"],
    },
    "data scientist": {
        "aliases": ["data science", "data analyst", "junior data scientist"],
        "core": ["python", "sql", "statistics", "machine learning"],
        "common": ["pandas", "numpy", "scikit-learn", "matplotlib", "seaborn", "data visualization", "data analysis", "tableau",
                   "power bi", "excel", "feature engineering", "jupyter", "xgboost", "spark", "deep learning"],
    },
    "full stack developer": {
        "aliases": ["full-stack developer", "full stack engineer", "fullstack developer", "mern stack developer", "software engineer", "software developer"],
        "core": ["javascript", "html", "css", "git", "rest apis", "sql"],
        "common": ["typescript", "react", "next.js", "node.js", "express.js", "mongodb", "postgresql", "tailwind css", "docker", "redux",
                   "authentication", "graphql", "aws", "jest", "ci/cd", "python", "vercel"],
    },
    "frontend developer": {
        "aliases": ["front-end developer", "frontend engineer", "ui developer", "react developer"],
        "core": ["javascript", "html", "css", "git"],
        "common": ["typescript", "react", "next.js", "vue.js", "angular", "redux", "tailwind css", "rest apis", "jest", "webpack", "vite",
                   "figma", "playwright", "cypress", "web security"],
    },
    "devops engineer": {
        "aliases": ["site reliability engineer", "sre", "cloud engineer", "platform engineer"],
        "core": ["linux", "git", "docker", "ci/cd"],
        "common": ["kubernetes", "aws", "google cloud", "azure", "terraform", "ansible", "jenkins", "github actions", "bash", "python",
                   "prometheus", "grafana", "nginx", "computer networks"],
    },
}

names = {s["name"] for s in S}
assert len(names) == len(S), "duplicate skill names"
for role, v in ROLES.items():
    for k in v["core"] + v["common"]:
        assert k in names, (role, k)

out = {
    "version": "2026.12-1",
    "note": "Curated baseline taxonomy. Role keyword sets are a starting baseline; Phase 8 measures demand from ingested postings.",
    "skills": S,
    "roles": ROLES,
}
dest = Path(__file__).resolve().parents[2] / "backend/app/services/skills/taxonomy.json"
dest.write_text(json.dumps(out, indent=1) + "\n")
print(f"{len(S)} skills, {len(ROLES)} roles -> {dest}")
