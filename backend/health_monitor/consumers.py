import json
from channels.generic.websocket import AsyncWebsocketConsumer


class HealthConsumer(AsyncWebsocketConsumer):
    """WebSocket consumer for real-time health updates."""
    
    async def connect(self):
        self.user_id = self.scope['url_route']['kwargs']['user_id']
        self.room_name = f'health_{self.user_id}'
        await self.channel_layer.group_add(self.room_name, self.channel_name)
        await self.accept()
    
    async def disconnect(self, close_code):
        await self.channel_layer.group_discard(self.room_name, self.channel_name)
    
    async def receive(self, text_data):
        # Echo or handle incoming messages if needed
        pass
    
    async def health_reading(self, event):
        """Send new health reading to client."""
        await self.send(text_data=json.dumps(event['data']))
    
    async def anomaly_alert(self, event):
        """Send anomaly alert to client."""
        await self.send(text_data=json.dumps({
            'type': 'alert',
            **event['data']
        }))
