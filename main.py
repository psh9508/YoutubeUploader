from pathlib import Path
import http.client
# import httplib2
import os
import random
import sys
import time
import pickle
import os.path
from typing import Any
import multiprocessing

from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request

SOURCE_FULL_PATH = r'E:\folder' # the folder that has the video files to be uploaded.
PLAYLIST_ID = 'PL~'             # the string that represents a playlist. It starts with 'PL'

RETRIABLE_STATUS_CODES = [500, 502, 503, 504]
MAX_RETRIES = 10
RETRIABLE_EXCEPTIONS = (
    IOError, http.client.NotConnected,
    http.client.IncompleteRead, http.client.ImproperConnectionState,
    http.client.CannotSendRequest, http.client.CannotSendHeader,
    http.client.ResponseNotReady, http.client.BadStatusLine
)

CLIENT_SECRETS_FILE = "client_secrets.json"
YOUTUBE_UPLOAD_SCOPE = ["https://www.googleapis.com/auth/youtube"]
YOUTUBE_API_SERVICE_NAME = "youtube"
YOUTUBE_API_VERSION = "v3"
MISSING_CLIENT_SECRETS_MESSAGE = """
WARNING: Please configure OAuth 2.0

To make this sample run you will need to populate the client_secrets.json file
found at:

   %s

with information from the API Console
https://console.cloud.google.com/

For more information about the client_secrets.json file format, please visit:
https://developers.google.com/api-client-library/python/guide/aaa_client_secrets
""" % os.path.abspath(os.path.join(os.path.dirname(__file__),
                                   CLIENT_SECRETS_FILE))

root = Path(SOURCE_FULL_PATH)

def get_authenticated_service():
    creds = None
    if os.path.exists("token.pickle"):
        with open("token.pickle", "rb") as token:
            creds = pickle.load(token)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file("client_secrets.json", YOUTUBE_UPLOAD_SCOPE)
            creds = flow.run_local_server(port=0)
        with open("token.pickle", "wb") as token:
            pickle.dump(creds, token)
    return build("youtube", "v3", credentials=creds)


def upload_video(youtube: Any, video_info: Path):
    body=dict(
        snippet=dict(
            title=video_info.stem
        ),
        status=dict(
            privacyStatus="unlisted"
        )
    )

    insert_request = youtube.videos().insert(
        part=",".join(body.keys()),
        body=body,
        media_body=MediaFileUpload(video_info, chunksize=-1, resumable=True)
    )
  
    video_id = resumable_upload(video_info.stem, insert_request)
    
    if PLAYLIST_ID:
        insert_video_to_playlist(youtube, video_id)


def resumable_upload(file_name:str, insert_request):
    response = None
    error = None
    retry = 0

    while response is None:
        try:
            print(f"[{file_name}] Uploading file...")
            status, response = insert_request.next_chunk()
            if response is not None:
                if 'id' in response:
                    print(f"Video id '{response['id']}' was successfully uploaded.")
                    return response['id']
                else:
                    exit(f"The upload failed with an unexpected response: {response}")

        except HttpError as e:
            if e.resp.status in RETRIABLE_STATUS_CODES:
                error = f"A retriable HTTP error {e.resp.status} occurred:\n{e.content}"
            else:
                raise

        except RETRIABLE_EXCEPTIONS as e:
            error = f"A retriable error occurred: {e}"

        if error is not None:
            print(error)
            retry += 1
            if retry > MAX_RETRIES:
                exit("No longer attempting to retry.")

            max_sleep = 2 ** retry
            sleep_seconds = random.random() * max_sleep
            print(f"Sleeping {sleep_seconds:.2f} seconds and then retrying...")
            time.sleep(sleep_seconds)
            error = None


def insert_video_to_playlist(youtube, video_id):
    request = youtube.playlistItems().insert(
        part="snippet",
        body={
            "snippet": {
                "playlistId": PLAYLIST_ID,
                "resourceId": {
                    "kind": "youtube#video",
                    "videoId": video_id
                }
            }
        }
    )
    response = request.execute()
    print(f"Video added to playlist: {response['id']}")


def upload_single_video(video_path):
    youtube = get_authenticated_service()
    try:
        upload_video(youtube, video_path)
        print(f"Uploaded {video_path.name} successfully")
        
        complete_dir = video_path.parent / 'complete'
        complete_dir.mkdir(exist_ok=True)

        dest_path = complete_dir / video_path.name
        video_path.rename(dest_path)
        print(f"Moved {video_path.name} to {dest_path}")

    except Exception as e:
        print(f"Failed to upload {video_path.name}: {e}")


if __name__ == '__main__':
    youtube = get_authenticated_service()

    video_paths = sorted(
        # it tries to get all files that end with .mp4
        # you can modify this according to your circumstances
        [p for p in root.glob("*.mp4") if p.is_file()],
        key=lambda x: x.name
    )

    pool = multiprocessing.Pool(processes=10)
    pool.map(upload_single_video, video_paths)

    pool.close()
    pool.join()

    print(f"All done!")