import logging

from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import InterviewSession
from core.serializers.hr_serializers import (
    AnswerEvaluationSerializer, InterviewSessionSerializer,
    RecordAnswerSerializer, SendInterviewSerializer,
)
from core.services import InterviewSessionService
from core.services.whatsapp import WhatsAppService

logger = logging.getLogger(__name__)


class InterviewAPIView(APIView):
    def handle_exception(self, exc):
        if isinstance(exc, (APIException, Http404, PermissionDenied)):
            return super().handle_exception(exc)
        if isinstance(exc, ValidationError):
            return Response({"detail": exc.messages}, status=400)
        if isinstance(exc, ValueError):
            return Response({"detail": str(exc)}, status=400)
        logger.error("Interview request failed", exc_info=(type(exc), exc, exc.__traceback__))
        return Response({"detail": "Unable to complete the interview request. Please retry."}, status=500)


class SendInterviewView(InterviewAPIView):
    def post(self, request):
        serializer = SendInterviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        session, invite = InterviewSessionService.send_invite(**serializer.validated_data)
        data = {"session": InterviewSessionSerializer(session).data, "invite_text": invite}
        if WhatsAppService.can_send():
            try:
                WhatsAppService.send("whatsapp:" + session.candidate_number, invite)
            except Exception:
                logger.exception("Interview invitation delivery failed for session %s", session.pk)
                data["warning"] = "Invite not delivered: WhatsApp sending failed. You can continue through the API."
        else:
            data["warning"] = "Invite not delivered: Twilio is not configured. You can continue through the API."
        return Response(data, status=201)


class InterviewSessionDetailView(InterviewAPIView):
    def get(self, request, pk):
        session = get_object_or_404(
            InterviewSession.objects.select_related("evaluation").prefetch_related("answers"), pk=pk
        )
        return Response(InterviewSessionSerializer(session).data)


class RecordAnswerView(InterviewAPIView):
    def post(self, request, pk):
        session = get_object_or_404(InterviewSession, pk=pk)
        serializer = RecordAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = InterviewSessionService.record_reply(session, serializer.validated_data["text"])
        return Response({**result, "status": session.status})


class EvaluateInterviewView(InterviewAPIView):
    def post(self, request, pk):
        session = get_object_or_404(InterviewSession, pk=pk)
        evaluation = InterviewSessionService.evaluate(session)
        return Response(AnswerEvaluationSerializer(evaluation).data, status=201)
