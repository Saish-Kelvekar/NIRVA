\# NIRVA — Fast Implementation Roadmap



\*\*Project:\*\* Offline Dandeli AI Assistant  

\*\*Target platform:\*\* Android  

\*\*Model:\*\* Fine-tuned Qwen2.5-0.5B-Instruct  

\*\*Local inference runtime:\*\* llama.cpp  

\*\*Implementation approach:\*\* Lightweight offline RAG with verified local knowledge



\## Objective



Complete the transition from the current fine-tuned language model to a reliable, locally grounded Android assistant.



NIRVA must work offline for its core functionality. The model, verified knowledge dataset, retrieval engine, and application safety logic will run on the user's device.



The implementation prioritizes reliability and delivery speed. Unnecessary infrastructure, cloud dependencies, vector databases, and additional model training are excluded from the initial implementation.



\## Implementation Roadmap



\### 1. Build the verified knowledge dataset



Create a structured, application-ready JSON knowledge dataset using the existing research in `data/raw\_facts.json` and its supporting source documentation.



Tasks:

\- Review existing fact records.

\- Include only facts marked `verified`.

\- Exclude `needs\_review` and `rejected` records.

\- Preserve source names and source URLs.

\- Organize facts by category and topic.

\- Identify time-sensitive information.

\- Add essential missing Dandeli facts only when supported by reliable sources.



\*\*Deliverable:\*\* A clean, structured knowledge dataset suitable for offline retrieval.



\### 2. Implement the retrieval engine



Build a lightweight local retrieval engine that searches the verified JSON dataset.



Tasks:

\- Normalize user queries.

\- Match relevant keywords and topics.

\- Rank relevant facts.

\- Return a small set of relevant evidence records.

\- Handle queries for which no reliable evidence is available.



The initial implementation will use keyword-based retrieval. Embeddings, vector databases, and external retrieval services are not required.



\*\*Deliverable:\*\* A locally executable retrieval module that returns relevant verified facts.



\### 3. Connect retrieval to Qwen



Integrate the retrieval engine with the fine-tuned Qwen model.



Tasks:

\- Receive the user's question.

\- Retrieve relevant knowledge records.

\- Construct a prompt containing the system instructions, retrieved evidence, and user question.

\- Require the model to answer using the supplied evidence.

\- Require an uncertainty response when evidence is insufficient.

\- Run inference through llama.cpp.



\*\*Deliverable:\*\* An evidence-grounded NIRVA inference pipeline.



\### 4. Add factuality and safety checks



Implement application-level safeguards that do not depend entirely on the language model.



Tasks:

\- Handle questions with no matching evidence.

\- Prevent unsupported factual claims where practical.

\- Add deterministic handling for medical emergencies and other critical safety situations.

\- Prevent unrelated questions from being treated as Dandeli-specific knowledge requests.

\- Distinguish stable facts from time-sensitive information.

\- Avoid presenting outdated prices, schedules, permissions, or availability as current.



\*\*Deliverable:\*\* A safety and response-validation layer around local inference.



\### 5. Test offline



Evaluate the complete grounded system before Android integration.



Tasks:

\- Run the existing NIRVA evaluation questions.

\- Compare grounded answers against the verified evidence.

\- Test questions with missing evidence.

\- Test safety and emergency scenarios.

\- Confirm that inference and retrieval work without an internet connection.

\- Record failures and fix critical issues.



\*\*Deliverable:\*\* An offline evaluation report and a validated integration candidate.



\### 6. Integrate into Android



Move the validated system into the Android application.



Tasks:

\- Integrate llama.cpp using the Android NDK.

\- Package the quantized GGUF model.

\- Package the verified knowledge dataset.

\- Implement local retrieval and prompt construction.

\- Connect the pipeline to the Android chat interface.

\- Store required application data locally.

\- Test installation, startup, inference, and retrieval on an Android device.



\*\*Deliverable:\*\* An Android application that runs NIRVA locally and supports offline conversations.



\## Architecture



```text

&#x20;            ANDROID APPLICATION

&#x20;                    |

&#x20;                    v

&#x20;             User's Question

&#x20;                    |

&#x20;                    v

&#x20;         Application Safety Layer

&#x20;                    |

&#x20;                    v

&#x20;          Local Knowledge Retrieval

&#x20;                    |

&#x20;                    v

&#x20;         Verified JSON Knowledge Base

&#x20;                    |

&#x20;                    v

&#x20;            Evidence + Question

&#x20;                    |

&#x20;                    v

&#x20;            Prompt Construction

&#x20;                    |

&#x20;                    v

&#x20;             llama.cpp Runtime

&#x20;                    |

&#x20;                    v

&#x20;            Quantized Qwen Model

&#x20;                    |

&#x20;                    v

&#x20;         Response Validation Layer

&#x20;                    |

&#x20;                    v

&#x20;              User's Answer

```



\## Implementation Constraints



1\. Core inference and knowledge retrieval must work offline.

2\. The model must run on the user's Android device.

3\. Do not introduce a cloud inference dependency.

4\. Use the existing fine-tuned model as the initial integration candidate.

5\. Do not start another training experiment unless evaluation demonstrates that it is necessary.

6\. Keep the initial retrieval implementation simple and maintainable.

7\. Never treat an unverified fact as verified.

8\. Do not invent information when the knowledge base lacks evidence.

9\. Clearly distinguish offline knowledge from information requiring live updates.



\## Current Project Assets



\- Fine-tuned Qwen2.5-0.5B-Instruct model.

\- Merged Hugging Face model.

\- F16 GGUF model.

\- Q4\_K\_M GGUF model.

\- llama.cpp Windows CPU binaries.

\- Existing fact research: `data/raw\_facts.json`.

\- Existing source documentation: `data/sources.md`.

\- Existing evaluation questions and grading criteria.

\- Model merge parity verification report.



\## Completion Criteria



The initial implementation is complete when:



\- Verified facts can be retrieved locally.

\- Retrieved evidence is injected into the Qwen prompt.

\- Unsupported questions are handled with appropriate uncertainty.

\- Critical safety cases receive deterministic handling.

\- The complete pipeline works without internet access.

\- Evaluation demonstrates improved factual grounding.

\- The Android application runs the model and retrieval engine directly on the device.



\*\*Priority:\*\* Deliver a functional, reliable offline Android application as quickly as possible without compromising essential safety and factuality requirements.
