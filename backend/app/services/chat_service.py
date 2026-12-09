"""Chat service coordinating conversation storage and the MultiMCPAgent."""

from app.core.agent import MultiMCPAgent
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.conversation_service import ConversationService


class ChatService:
    """Application service handling chat turns and confirmation replies."""

    def __init__(
        self,
        agent: MultiMCPAgent,
        conversation_service: ConversationService,
    ) -> None:
        self.agent = agent
        self.conversation_service = conversation_service

    async def process_message(self, request: ChatRequest) -> ChatResponse:
        """Process a user chat request and persist updated conversation state."""
        record = self.conversation_service.get_or_create(request.conversation_id)
        response = await self.agent.run_turn(
            record=record,
            user_message=request.message,
            confirmation_id=request.confirmation_id,
            confirmed=request.confirmed,
        )
        self.conversation_service.save(record)
        return response
