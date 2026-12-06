"""Curated learning material: practice exercises, topics, rough effort and official documentation.

Everything here is deterministic and reviewable. Resource links point only to official documentation or
long-standing free references; skills without a curated link get a plain "official documentation"
pointer with no URL rather than a guessed one. Hour figures are rough planning estimates, labelled as
such wherever they are shown.
"""

from __future__ import annotations

from app.services.skills.taxonomy import get_taxonomy

# Order in which categories are usually learned: foundations first, deployment last.
LEARNING_ORDER = {
    "fundamentals": 0,
    "language": 1,
    "database": 2,
    "backend": 3,
    "frontend": 3,
    "ml_data": 4,
    "tool": 5,
    "cloud_devops": 6,
}

# Hours to get from "not on the profile" to "can use it in a project", by category.
BASE_HOURS = {
    "language": 40,
    "backend": 30,
    "frontend": 30,
    "database": 20,
    "cloud_devops": 20,
    "ml_data": 35,
    "tool": 8,
    "fundamentals": 25,
}
HOURS_OVERRIDE = {
    "kubernetes": 30,
    "system design": 30,
    "deep learning": 50,
    "machine learning": 50,
    "aws": 30,
    "data structures": 40,
    "algorithms": 40,
    "git": 8,
    "sql": 20,
    "rest apis": 15,
    "unit testing": 12,
    "ci/cd": 12,
    "linux": 15,
    "docker": 15,
}
IMPROVE_FACTOR = 0.5  # "needs improvement" needs roughly half the time of starting from scratch

EXERCISES = {
    "language": "Solve 10–15 small problems in {s}, then rewrite one module of an existing project in idiomatic {s} "
    "with tests.",
    "backend": "Build a small REST service with {s}: CRUD endpoints, input validation, authentication on one "
    "route, and tests.",
    "frontend": "Rebuild one screen of a project you know in {s}: fetch real data, handle loading and error "
    "states, and make it work on a phone.",
    "database": "Model a small domain in {s}, load sample data, and answer 10 realistic questions with queries "
    "(joins, aggregates, and one index you can justify).",
    "cloud_devops": "Set up {s} for one of your existing projects end to end, and document every step in its "
    "README so someone else can repeat it.",
    "ml_data": "Train and evaluate a model on a public dataset using {s}; report metrics on a held-out split and "
    "write up what didn't work.",
    "tool": "Use {s} on one of your existing projects and commit the result (configuration, tests or report) to "
    "its repository.",
    "fundamentals": "Study {s} with one focused resource, then apply it: implement or diagram it for a project "
    "you already have.",
}
EXERCISE_OVERRIDE = {
    "docker": "Containerise one of your projects with a multi-stage Dockerfile and a docker compose file that "
    "also starts its database.",
    "git": "Work on a project using feature branches and pull requests; resolve at least one merge conflict and "
    "write clear commit messages.",
    "sql": "Answer 20 questions over a public dataset in SQL, including window functions and a query you made "
    "faster with an index.",
    "rest apis": "Design and document (OpenAPI) a small API with pagination, filtering, proper status codes and "
    "error bodies.",
    "system design": "Write a one-page design for a URL shortener or a news feed: API, data model, scaling, "
    "caching and failure modes.",
    "data structures": "Implement a hash map, heap and trie from scratch with tests, then solve 20 problems "
    "that use them.",
    "algorithms": "Solve 30 problems across sorting, two pointers, BFS/DFS, binary search and dynamic "
    "programming; explain the complexity of each.",
    "unit testing": "Add tests to an existing project until its core logic is covered, including edge cases and "
    "one test that uses a fake external service.",
    "ci/cd": "Add a pipeline to a project that lints, tests and builds on every push, and fails on a broken test.",
    "github actions": "Add a workflow to a project that lints, tests and builds on every push, with dependency "
    "caching.",
    "kubernetes": "Deploy a containerised project to a local cluster (kind or minikube) with a Deployment, "
    "Service, ConfigMap and health checks.",
    "aws": "Deploy a small app on AWS using one compute service and one storage service, then tear it down; "
    "note the cost of each piece.",
    "rag": "Build retrieval-augmented question answering over a document set, and measure retrieval quality "
    "on 20 questions you write.",
    "large language models": "Build a small feature on an LLM API with structured output and validation, and "
    "evaluate it on 20 test inputs.",
    "machine learning": "Take one tabular dataset through the full loop: baseline, feature engineering, two "
    "models, cross-validation and an error analysis.",
    "deep learning": "Train a small neural network in PyTorch or TensorFlow on an image or text dataset, and "
    "compare it with a simple baseline.",
    "microservices": "Split one of your projects into two services that talk over HTTP or a queue; give each "
    "its own database, add health checks, and write down what got harder.",
    "authentication": "Add sign-up, login and logout to a project with hashed passwords and short-lived tokens; "
    "test that one user can't read another user's data.",
    "caching": "Put a cache in front of one slow endpoint of a project, measure response times before and "
    "after, and handle invalidation when the data changes.",
    "distributed systems": "Read about consistency, replication and failure, then run two instances of a "
    "service behind a load balancer and test what happens when one stops.",
    "graphql": "Add a GraphQL endpoint next to an existing REST API for one resource, with a query, a mutation "
    "and pagination.",
    "object-oriented programming": "Refactor one of your projects around clear classes and interfaces; write "
    "down which design choices made the code easier to test.",
    "kafka": "Run a single-node Kafka with Docker Compose, publish events from one of your projects, and "
    "consume them in a separate process.",
    "linux": "Do all work on one project from the terminal for a week: processes, permissions, logs, ssh and a "
    "shell script that automates a chore.",
}

TOPICS = {
    "language": [
        "Syntax and core types",
        "Control flow and functions",
        "Collections",
        "Error handling",
        "Modules and packaging",
        "Testing",
    ],
    "backend": [
        "Routing and request handling",
        "Validation and error responses",
        "Persistence",
        "Authentication",
        "Testing",
        "Deployment basics",
    ],
    "frontend": ["Components and state", "Data fetching", "Forms", "Routing", "Accessibility", "Testing"],
    "database": ["Data modelling", "Queries and joins", "Indexes", "Transactions", "Backups and migrations"],
    "cloud_devops": [
        "Core concepts",
        "Setup on a real project",
        "Configuration and secrets",
        "Monitoring",
        "Cost and clean-up",
    ],
    "ml_data": [
        "Core concepts",
        "Data preparation",
        "Training and evaluation",
        "Common pitfalls",
        "A complete worked example",
    ],
    "tool": ["Core workflow", "Configuration", "Use on a real project"],
    "fundamentals": ["Core concepts", "Worked examples", "Practice problems", "Applying it in a project"],
}

RESOURCES: dict[str, tuple[str, str]] = {
    "python": ("The Python Tutorial", "https://docs.python.org/3/tutorial/"),
    "java": ("Learn Java (dev.java)", "https://dev.java/learn/"),
    "javascript": ("MDN JavaScript Guide", "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide"),
    "typescript": ("TypeScript Handbook", "https://www.typescriptlang.org/docs/handbook/intro.html"),
    "go": ("A Tour of Go", "https://go.dev/tour/"),
    "rust": ("The Rust Programming Language", "https://doc.rust-lang.org/book/"),
    "c++": ("LearnCpp", "https://www.learncpp.com/"),
    "kotlin": ("Kotlin documentation", "https://kotlinlang.org/docs/getting-started.html"),
    "html": ("MDN HTML", "https://developer.mozilla.org/en-US/docs/Web/HTML"),
    "css": ("MDN CSS", "https://developer.mozilla.org/en-US/docs/Web/CSS"),
    "sql": ("PostgreSQL tutorial: the SQL language", "https://www.postgresql.org/docs/current/tutorial-sql.html"),
    "fastapi": ("FastAPI tutorial", "https://fastapi.tiangolo.com/tutorial/"),
    "django": ("Django tutorial", "https://docs.djangoproject.com/en/stable/intro/tutorial01/"),
    "flask": ("Flask tutorial", "https://flask.palletsprojects.com/en/stable/tutorial/"),
    "spring boot": ("Spring Boot guide", "https://spring.io/guides/gs/spring-boot/"),
    "node.js": ("Learn Node.js", "https://nodejs.org/en/learn/getting-started/introduction-to-nodejs"),
    "express.js": ("Express getting started", "https://expressjs.com/en/starter/installing.html"),
    "graphql": ("Learn GraphQL", "https://graphql.org/learn/"),
    "rest apis": ("MDN: An overview of HTTP", "https://developer.mozilla.org/en-US/docs/Web/HTTP/Overview"),
    "react": ("React: Learn", "https://react.dev/learn"),
    "next.js": ("Learn Next.js", "https://nextjs.org/learn"),
    "vue.js": ("Vue guide", "https://vuejs.org/guide/introduction.html"),
    "angular": ("Angular tutorials", "https://angular.dev/tutorials"),
    "tailwind css": ("Tailwind CSS docs", "https://tailwindcss.com/docs"),
    "flutter": ("Flutter: get started", "https://docs.flutter.dev/get-started"),
    "git": ("Pro Git (free book)", "https://git-scm.com/book/en/v2"),
    "pytest": ("pytest: get started", "https://docs.pytest.org/en/stable/getting-started.html"),
    "jest": ("Jest: getting started", "https://jestjs.io/docs/getting-started"),
    "playwright": ("Playwright docs", "https://playwright.dev/docs/intro"),
    "postgresql": ("PostgreSQL tutorial", "https://www.postgresql.org/docs/current/tutorial.html"),
    "mongodb": ("MongoDB manual", "https://www.mongodb.com/docs/manual/"),
    "redis": ("Redis docs", "https://redis.io/docs/latest/"),
    "aws": ("AWS documentation", "https://docs.aws.amazon.com/"),
    "google cloud": ("Google Cloud documentation", "https://cloud.google.com/docs"),
    "azure": ("Azure documentation", "https://learn.microsoft.com/en-us/azure/"),
    "docker": ("Docker: get started", "https://docs.docker.com/get-started/"),
    "kubernetes": ("Kubernetes basics", "https://kubernetes.io/docs/tutorials/kubernetes-basics/"),
    "terraform": ("Terraform tutorials", "https://developer.hashicorp.com/terraform/tutorials"),
    "github actions": ("GitHub Actions docs", "https://docs.github.com/en/actions"),
    "ci/cd": ("GitHub Actions docs", "https://docs.github.com/en/actions"),
    "kafka": ("Apache Kafka documentation", "https://kafka.apache.org/documentation/"),
    "machine learning": (
        "Google Machine Learning Crash Course",
        "https://developers.google.com/machine-learning/crash-course",
    ),
    "deep learning": ("Deep Learning (Goodfellow et al., free online)", "https://www.deeplearningbook.org/"),
    "pytorch": ("PyTorch tutorials", "https://pytorch.org/tutorials/"),
    "tensorflow": ("TensorFlow tutorials", "https://www.tensorflow.org/tutorials"),
    "keras": ("Keras: getting started", "https://keras.io/getting_started/"),
    "scikit-learn": ("scikit-learn: getting started", "https://scikit-learn.org/stable/getting_started.html"),
    "pandas": ("pandas: getting started", "https://pandas.pydata.org/docs/getting_started/index.html"),
    "numpy": ("NumPy for absolute beginners", "https://numpy.org/doc/stable/user/absolute_beginners.html"),
    "hugging face": ("Hugging Face courses", "https://huggingface.co/learn"),
    "mlflow": ("MLflow documentation", "https://mlflow.org/docs/latest/"),
    "airflow": ("Apache Airflow documentation", "https://airflow.apache.org/docs/"),
    "spark": ("Spark quick start", "https://spark.apache.org/docs/latest/quick-start.html"),
    "opencv": ("OpenCV tutorials", "https://docs.opencv.org/4.x/d9/df8/tutorial_root.html"),
    "statistics": ("OpenIntro Statistics (free book)", "https://www.openintro.org/book/os/"),
    "system design": ("System Design Primer", "https://github.com/donnemartin/system-design-primer"),
    "web security": ("OWASP Top Ten", "https://owasp.org/www-project-top-ten/"),
    "power bi": (
        "Power BI training (Microsoft Learn)",
        "https://learn.microsoft.com/en-us/training/powerplatform/power-bi",
    ),
}

ALLOWED_RESOURCE_URLS = frozenset(url for _, url in RESOURCES.values())


def category(skill: str) -> str:
    return get_taxonomy().category(skill) or "fundamentals"


def display(skill: str) -> str:
    try:
        return get_taxonomy().display(skill)
    except KeyError:
        return skill


def exercise(skill: str) -> str:
    if skill in EXERCISE_OVERRIDE:
        return EXERCISE_OVERRIDE[skill]
    return EXERCISES.get(category(skill), EXERCISES["fundamentals"]).format(s=display(skill))


def topics(skill: str) -> list[str]:
    return list(TOPICS.get(category(skill), TOPICS["fundamentals"]))


def hours(skill: str, status: str) -> float:
    base = HOURS_OVERRIDE.get(skill) or BASE_HOURS.get(category(skill), 20)
    return float(round(base * (IMPROVE_FACTOR if status == "needs_improvement" else 1.0)))


def resources(skill: str) -> list[dict]:
    if skill in RESOURCES:
        title, url = RESOURCES[skill]
        return [{"title": title, "url": url, "kind": "official"}]
    # No curated link: say so rather than guess a URL.
    return [
        {
            "title": f"No curated link yet: search for an up-to-date {display(skill)} guide",
            "url": None,
            "kind": "search",
        }
    ]


def learning_order(skill: str) -> int:
    return LEARNING_ORDER.get(category(skill), 3)
