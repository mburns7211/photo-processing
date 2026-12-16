import os
from urllib.parse import unquote_plus

import boto3

from web_version import is_derived_key, put_thumbnail, put_web_version, thumb_key, web_key

# Initialize S3 client
s3_client = boto3.client('s3')

# Processed (watermarked) photos go here; web-sized copies go under web/ and grid
# thumbnails under thumb/ in the same bucket.
DESTINATION_BUCKET = os.environ.get("PROCESSED_BUCKET", "mjburns-processed-photos")


import random
from PIL import Image, ImageDraw, ImageFont

# TODO FUTURE UPDATES
# add custom font, 
# add number of watermarks, 
# add support for watermark image
# add support for output file types

def add_watermark(image_path, text, output_path, font_size=36, opacity=128, watermark_count=5):
    """
    Adds custom watermark to an image and saves the result.

    :param image_path: Path to the input image.
    :param text: Watermark text to be added.
    :param output_path: Path to save the watermarked image.
    :param font_size: Size of the watermark text.
    :param opacity: Opacity of the watermark (0-255).
    :param watermark_count: number of watermarks to overlay
    """

    try:
        image = Image.open(image_path).convert("RGBA")
        
        txt_overlay = Image.new("RGBA", image.size, (255,255,255,0))
        
        font = ImageFont.load_default()

        draw = ImageDraw.Draw(txt_overlay)

        text_width = draw.textlength(text, font=font)
        text_height = font_size

        # Generate random non-overlapping positions
        positions = []
        attempts = 0
        max_attempts = 100

        while len(positions) < watermark_count and attempts < max_attempts:
            x = random.randint(0, image.size[0] - int(text_width))
            y = random.randint(0, image.size[1] - int(text_height))
            new_position = (x, y)

            # Check for overlap with existing positions
            overlap = False
            for pos in positions:
                if abs(pos[0] - x) < text_width and abs(pos[1] - y) < text_height:
                    overlap = True
                    break

            if not overlap:
                positions.append(new_position)
            attempts += 1

        # Add text to the overlay at the calculated positions
        for position in positions:
            draw.text(position, text, font=font, fill=(0, 0, 0, opacity))

        watermarked = Image.alpha_composite(image, txt_overlay)

        watermarked.convert("RGB").save(output_path, "JPEG")

        print(f"Watermarked image saved to {output_path}")

    except Exception as e:
        print(f"Error: {e}")
        raise e

def lambda_handler(event, context):
    for record in event['Records']:
        source_bucket = record['s3']['bucket']['name']
        # Keys in S3 event notifications are URL-encoded (spaces arrive as '+').
        object_key = unquote_plus(record['s3']['object']['key'])

        # The trigger is the raw bucket only, but never process our own web/ or thumb/ copies.
        if source_bucket == DESTINATION_BUCKET or is_derived_key(object_key):
            print(f"Skipping {source_bucket}/{object_key}")
            continue

        # Step 1: Define temporary file paths
        tmp_input_path = "/tmp/input_image.jpg"
        tmp_output_path = "/tmp/output_image.jpg"

        # Step 2: Download image from S3 to Lambda /tmp/
        s3_client.download_file(source_bucket, object_key, tmp_input_path)

        # Step 3: Process image using multiwatermark function
        text = "Matt Burns Photography"
        add_watermark(tmp_input_path, text, tmp_output_path, font_size=128, opacity=128, watermark_count=20)

        # Step 4: Upload processed image to S3
        s3_client.upload_file(tmp_output_path, DESTINATION_BUCKET, object_key,
                              ExtraArgs={"ContentType": "image/jpeg"})
        print(f"Processed image uploaded to {DESTINATION_BUCKET}/{object_key}")

        # Step 5: Upload the web-sized copy (web/<key>) and grid thumbnail (thumb/<key>)
        with open(tmp_output_path, "rb") as f:
            data = f.read()
        size = put_web_version(s3_client, DESTINATION_BUCKET, object_key, data)
        print(f"Web version uploaded to {DESTINATION_BUCKET}/{web_key(object_key)} ({size} bytes)")
        size = put_thumbnail(s3_client, DESTINATION_BUCKET, object_key, data)
        print(f"Thumbnail uploaded to {DESTINATION_BUCKET}/{thumb_key(object_key)} ({size} bytes)")
